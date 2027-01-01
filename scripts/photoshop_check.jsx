// Run the generated run.jsx in a new exchange directory, never the template.
(function() {
    var files=/*CASES*/[];
    if (!files.length) throw new Error("Use scripts.check_profiles --prepare first.");
    var root=new File($.fileName).parent;
    var log=new File(root.fsName+"/photoshop.tsv");
    if(log.exists) throw new Error("This test folder has already been processed.");
    function save(doc,prefix,name) {
        var f=new File(root.fsName+"/"+prefix+name+".tif");
        if(f.exists) throw new Error("Output already exists");
        var opt=new TiffSaveOptions();
        opt.embedColorProfile=true;
        opt.layers=false;
        opt.imageCompression=TIFFEncoding.NONE;
        opt.byteOrder=ByteOrder.IBM;
        doc.saveAs(f,opt,true,Extension.LOWERCASE);
    }
    var original=app.displayDialogs, active=app.documents.length?app.activeDocument:null;
    var errors=0;
    log.encoding="UTF8";
    if(!log.open("w")) throw new Error("Cannot create test log");
    try {
        app.displayDialogs=DialogModes.NO;
        log.writeln("Photoshop\t"+app.version);
        for(var i=0;i<files.length;i++){
            var name=files[i],doc=null;
            try {
                var f=new File(root.fsName+"/"+name);
                if(!f.exists) throw new Error("Missing sample");
                for(var j=0;j<app.documents.length;j++){
                    if(app.documents[j].name===name) throw new Error("Sample name already in use");
                }
                doc=app.open(f);
                log.writeln([name,doc.mode,doc.bitsPerChannel,doc.colorProfileName,doc.layers.length,
                             doc.width.as("px"),doc.height.as("px")].join("\t"));
                save(doc,"back-",name);
                if(/\.tif$/i.test(name)&&doc.bitsPerChannel===BitsPerChannelType.SIXTEEN){
                    doc.convertProfile("sRGB IEC61966-2.1",Intent.RELATIVECOLORIMETRIC,true,false);
                    save(doc,"srgb-",name);
                }
            } catch(e){
                log.writeln("ERROR\t"+name+"\t"+e.line+"\t"+e.toString());
                errors++;
            } finally {
                if(doc) doc.close(SaveOptions.DONOTSAVECHANGES);
            }
        }
    } finally {
        app.displayDialogs=original;
        log.close();
        if(active) app.activeDocument=active;
    }
    return "Photoshop "+app.version+", "+files.length+" charts, "+errors+" errors.";
})();
