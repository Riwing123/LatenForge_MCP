(function(){
 var files=/*CASES*/[];
 if(!files.length)throw new Error("Use scripts.compare_raw --prepare first");
 var root=new File($.fileName).parent;
 var log=new File(root.fsName+"/acr.tsv");
 if(log.exists) throw new Error("Already run");
 log.encoding="UTF8";
 if(!log.open("w")) throw new Error("Log not writable");
 var mode=app.displayDialogs,active=app.documents.length?app.activeDocument:null,errors=0;
 try{
  app.displayDialogs=DialogModes.NO;
  log.writeln("PS\t"+app.version);
  for(var i=0;i<files.length;i++){
   var key=files[i],doc=null;
   try{
    var source=new File(root.fsName+"/"+key+".ARW");
    var output=new File(root.fsName+"/"+key+".tif");
    if(!source.exists || output.exists)throw new Error("Check test copies");
    for(var j=0;j<app.documents.length;j++)if(app.documents[j].name.toLowerCase()===(key+".arw"))throw new Error("Name in use");
    var o=new CameraRAWOpenOptions();
    o.settings=CameraRAWSettingsType.SELECTEDIMAGE;
    o.colorSpace=ColorSpaceType.SRGB;
    o.bitsPerChannel=BitsPerChannelType.SIXTEEN;
    doc=app.open(source,o);
    log.writeln([key,doc.colorProfileName,doc.bitsPerChannel,doc.width.as("px"),doc.height.as("px")].join("\t"));
    var cfg=new File(root.fsName+"/"+key+"-read.xmp");
    if(cfg.exists)throw new Error("Output already exists");
    cfg.encoding="UTF8";cfg.open("w");cfg.write(doc.xmpMetadata.rawData);cfg.close();
    var t=new TiffSaveOptions();
    t.layers=false;t.embedColorProfile=true;t.imageCompression=TIFFEncoding.NONE;t.byteOrder=ByteOrder.IBM;
    doc.saveAs(output,t,true,Extension.LOWERCASE);
   }catch(e){log.writeln("ERROR\t"+key+"\t"+e.line+"\t"+e.toString());errors++;}
   finally{if(doc)doc.close(SaveOptions.DONOTSAVECHANGES);}
  }
 }finally{
  app.displayDialogs=mode;log.close();
  if(active)app.activeDocument=active;
 }
 return "Camera Raw copies "+files.length+", errors "+errors;
})();
