// SPDX-License-Identifier: GPL-3.0-or-later
// Compiled in the RawTherapee 5.13 CLI target by scripts/build_rt_worker.ps1.
// stdin is a private pipe. Only the server chooses the image and working directory.
#include "config.h"
#include "options.h"
#include "rtengine/iimage.h"
#include "rtengine/imagefloat.h"
#include "rtengine/iccstore.h"
#include "rtengine/procparams.h"
#include "rtengine/procevents.h"
#include "rtengine/rtengine.h"
#include "rtengine/refreshmap.h"
#include <giomm.h>
#include <condition_variable>
#include <chrono>
#include <memory>
#include <cstring>
#include <iostream>
#include <mutex>
#include <clocale>
#include <tiffio.h>
#include <windows.h>

// Only the worker's private build of ProcParams::load reads this buffer.
namespace rtengine { namespace procparams {
    const char* lf_worker_profile = nullptr;
    std::string lf_expanded_profile;
} }

using namespace rtengine;
using namespace rtengine::procparams;

namespace {
constexpr size_t capacity = 32u << 20;
struct Exchange {
    HANDLE handle;
    unsigned char* bytes;
    explicit Exchange(const std::string& name) :
        handle(OpenFileMappingA(FILE_MAP_WRITE, FALSE, name.c_str())),
        bytes(handle ? static_cast<unsigned char*>(MapViewOfFile(handle, FILE_MAP_WRITE, 0, 0, capacity)) : nullptr) {}
    ~Exchange() {
        if (bytes) UnmapViewOfFile(bytes);
        if (handle) CloseHandle(handle);
    }
};

int refresh(const std::string& action, const ProcParams& params) {
    if (action == "exposure" || action == "vibrance") {
        // RT's generic AUTOEXP invalidates the input for spot and HDR tools.
        // With these off, retain the previous demosaiced, white-balanced input.
        if (!params.spot.enabled && !params.dehaze.enabled && !params.fattal.enabled &&
            !params.locallab.enabled && !params.retinex.enabled) {
            return M_AUTOEXP | RGBCURVE;
        }
        return AUTOEXP;
    }
    if (action == "white") return WB;
    if (action == "shadows") return LUMINANCECURVE;
    if (action == "detail") return SHARPENING;
    if (action == "rgb") return ALLNORAW;
    if (action == "autoexp") return AUTOEXP;
    return FIRST;
}
}

class Preview final : public PreviewImageListener {
    IImage8* image = nullptr;
    std::mutex mutex;
    std::condition_variable updated;
    int w = 0, h = 0;
    bool ready = false;
    unsigned char* pixels;
public:
    explicit Preview(unsigned char* buffer) : pixels(buffer) {}
    void setImage(IImage8* img, double, const CropParams&, const CropGuideParams&) override {
        image = img;
    }
    void delImage(IImage8* img) override {
        if (image == img) image = nullptr;
        delete img;
    }
    void imageReady(const CropParams&, const CropGuideParams&) override {
        std::lock_guard<std::mutex> lock(mutex);
        if (!image) return;
        w = image->getWidth();
        h = image->getHeight();
        if (w <= 0 || h <= 0 || size_t(w) * h > capacity / 3) {
            w = h = 0;
        } else {
            std::memcpy(pixels, image->getData(), size_t(w) * h * 3);
        }
        ready = true;
        updated.notify_one();
    }
    bool render(StagedImageProcessor& processor, const ProcParams& p, int flags) {
        std::unique_lock<std::mutex> lock(mutex);
        ready = false;
        *processor.beginUpdateParams() = p;
        processor.endUpdateParams(flags);
        if (!updated.wait_for(lock, std::chrono::seconds(65), [&]{return ready;})) return false;
        if (!w || !h) return false;
        std::cout << "LF_FRAME " << w << ' ' << h << std::endl;
        return true;
    }
};

// Full development uses a separate process. Nothing from the preview's
// scaled processor, monitor conversion or simplified refresh flags is used.
int develop(InitialImage* initial, Exchange& memory, double loadMs) {
    using Clock = std::chrono::steady_clock;
    constexpr size_t slot = capacity / 2;
    size_t length;
    while (std::cin >> length && length) {
        if (length > (1u << 20) || memory.bytes[length]) return 10;
        const auto start = Clock::now();
        AutoPartialProfile profile;
        lf_worker_profile = reinterpret_cast<const char*>(memory.bytes);
        if (profile.load("lf-memory.pp3")) return 11;
        lf_worker_profile = nullptr;
        ProcParams params;
        profile.applyTo(&params);
        // Same non-fast pipeline, partial-profile merge and scanline
        // conversion as rth-cli -p ... -t -b32. No TIFF container is needed.
        int error = 0;
        auto* job = ProcessingJob::create(initial, params, false);
        if (!job) return 12;
        std::unique_ptr<IImagefloat> image(processImage(job, error, nullptr));
        auto* result = dynamic_cast<Imagefloat*>(image.get());
        if (error || !result) return 13;
        const int w = image->getWidth(), h = image->getHeight();
        if (w < 1 || h < 1 || size_t(w)*h > 130000000 || size_t(w)*12 > slot) return 14;
        const auto icc = ICCStore::getInstance()->getContent(params.icm.outputProfile);
        const auto& data = icc.getData();
        lf_expanded_profile.clear();
        if (params.save("lf-expanded.pp3") || data.empty() || data.size() > (8u << 20)
                || lf_expanded_profile.empty() || lf_expanded_profile.size() > (1u << 20)) return 15;
        std::memcpy(memory.bytes, data.data(), data.size());
        std::memcpy(memory.bytes + data.size(), lf_expanded_profile.data(), lf_expanded_profile.size());
        const double processMs = std::chrono::duration<double,std::milli>(Clock::now()-start).count();
        std::cout << "LF_RESULT " << w << ' ' << h << ' ' << data.size() << ' '
                  << lf_expanded_profile.size() << ' ' << loadMs << ' ' << processMs << std::endl;
        loadMs = 0;
        // Two slots let Little CMS consume a stripe while RT emits the next.
        // Acknowledgments transfer ownership, including before the next PP3.
        int ack;
        if (!(std::cin >> ack) || ack != -1) return 16;
        const int rows = int(slot / (size_t(w) * 12));
        int index = 0;
        for (int y = 0; y < h; y += rows, ++index) {
            if (index >= 2 && (!(std::cin >> ack) || ack != index-2)) return 17;
            const int count = std::min(rows, h-y);
            auto* dst = memory.bytes + slot * (index % 2);
            for (int i = 0; i < count; ++i)
                result->getScanline(y+i, dst + size_t(i)*w*12, 32, true);
            std::cout << "LF_ROWS " << index << ' ' << count << std::endl;
        }
        for (int j = std::max(0,index-2); j < index; ++j)
            if (!(std::cin >> ack) || ack != j) return 18;
        image.reset();
        std::cout << "LF_DONE" << std::endl;
    }
    return 0;
}

int main(int argc, char** argv) {
    setlocale(LC_ALL, "");
    setlocale(LC_NUMERIC, "C");
    Gio::init();
    TIFFSetWarningHandler(nullptr);
    std::string root, source;
    if (!std::getline(std::cin, root) || !std::getline(std::cin, source)) return 1;
    App::get().setArgv0(root);
    auto& settings = App::get().mut_options().rtSettings;
    settings.lensfunDbDirectory = Glib::build_filename(root, "share", "lensfun");
    settings.lensfunDbBundleDirectory = settings.lensfunDbDirectory;
    Options::load(false);
    int raw, scale = 0, error = 0;
    std::string name;
    if (!(std::cin >> raw >> name)) return 2;
    Exchange memory(name);
    if (!memory.bytes) return 2;
    auto start = std::chrono::steady_clock::now();
    auto* initial = InitialImage::load(source, raw != 0, &error, nullptr);
    if (error || !initial) return 3;
    if (argc == 2 && std::string(argv[1]) == "--develop") {
        int code = develop(initial, memory, std::chrono::duration<double,std::milli>(
            std::chrono::steady_clock::now()-start).count());
        initial->decreaseRef();
        return code;
    }
    Preview preview(memory.bytes);
    auto* processor = StagedImageProcessor::create(initial);
    processor->setPreviewImageListener(&preview);
    processor->setMonitorProfile("", RI_RELATIVE);
    std::string action;
    bool first = true;
    while (std::cin >> action && action != "close") {
        int requested;
        size_t length;
        if (!(std::cin >> requested >> length) || requested < 1 || requested > 256 ||
            !length || length > (1u << 20) || memory.bytes[length]) return 4;
        // One producer at a time. The PP3 is fully consumed before we reuse
        // the mapping for RGB. LF_FRAME transfers ownership back to Python.
        ProcParams params;
        lf_worker_profile = reinterpret_cast<const char*>(memory.bytes);
        if (params.load("lf-memory.pp3")) return 4;
        lf_worker_profile = nullptr;
        int flags = first ? FIRST : refresh(action, params);
        if (scale != requested) {
            processor->stopProcessing();
            processor->setPreviewScale(requested);
            scale = requested;
            flags |= ALLNORAW;
        }
        // RT otherwise suppresses imageReady for a scale-only request, a
        // numerically unchanged PP3, or a tool only visible in 1:1 crops.
        if (!preview.render(*processor, params, flags | M_MONITOR)) return 5;
        first = false;
    }
    processor->stopProcessing();
    StagedImageProcessor::destroy(processor);
    return 0;
}
