// SPDX-License-Identifier: GPL-3.0-or-later
// Compiled in the RawTherapee 5.13 CLI target by scripts/build_rt_worker.ps1.
// stdin is a private pipe. Only the server chooses the image and working directory.
#include "config.h"
#include "options.h"
#include "rtengine/iimage.h"
#include "rtengine/procparams.h"
#include "rtengine/procevents.h"
#include "rtengine/rtengine.h"
#include <giomm.h>
#include <condition_variable>
#include <fstream>
#include <iostream>
#include <mutex>
#include <vector>
#include <clocale>
#include <tiffio.h>

using namespace rtengine;
using namespace rtengine::procparams;

class Preview final : public PreviewImageListener {
    IImage8* image = nullptr;
    std::mutex mutex;
    std::condition_variable updated;
    int w = 0, h = 0;
    bool ready = false;
    std::vector<unsigned char> rgb;
public:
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
        rgb.assign(image->getData(), image->getData() + size_t(w)*h*3);
        ready = true;
        updated.notify_one();
    }
    bool render(StagedImageProcessor& processor, const ProcParams& p, ProcEventCode event) {
        std::unique_lock<std::mutex> lock(mutex);
        ready = false;
        *processor.beginUpdateParams() = p;
        processor.endUpdateParams(event);
        if (!updated.wait_for(lock, std::chrono::seconds(65), [&]{return ready;})) return false;
        std::ofstream out("preview.rgb", std::ios::binary | std::ios::trunc);
        out.write(reinterpret_cast<const char*>(rgb.data()), rgb.size());
        out.close();
        if (!out) return false;
        std::cout << "LF_FRAME " << w << ' ' << h << std::endl;
        return true;
    }
};

int main() {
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
    int raw, scale, error = 0;
    if (!(std::cin >> raw >> scale) || scale < 1 || scale > 256) return 2;
    auto* initial = InitialImage::load(source, raw != 0, &error, nullptr);
    if (error || !initial) return 3;
    Preview preview;
    auto* processor = StagedImageProcessor::create(initial);
    processor->setPreviewImageListener(&preview);
    processor->setPreviewScale(scale);
    processor->setMonitorProfile("", RI_RELATIVE);
    std::string action;
    bool first = true;
    while (std::cin >> action && action != "close") {
        ProcParams params;
        if (params.load("frame.pp3")) return 4;
        auto event = first ? EvPhotoLoaded :
            action == "exposure" ? EvExpComp :
            action == "white" ? EvWBTemp :
            action == "shadows" ? EvSHEnabled :
            action == "vibrance" ? EvVibranceEnabled : EvProfileChanged;
        if (!preview.render(*processor, params, event)) return 5;
        first = false;
    }
    processor->stopProcessing();
    StagedImageProcessor::destroy(processor);
    return 0;
}
