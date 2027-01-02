// Upload the verified crop without re-encoding it as an image file. The
// texture holds integer sRGB samples, so there is no extra transfer curve.
export function viewportRenderer(canvas:HTMLCanvasElement,onLoss:()=>void){
  if(new Uint8Array(new Uint16Array([1]).buffer)[0]!==1)return null
  const gl=canvas.getContext('webgl2',{alpha:false,antialias:false,depth:false,stencil:false,
    preserveDrawingBuffer:true,failIfMajorPerformanceCaveat:true})
  if(!gl)return null
  const program=gl.createProgram(),texture=gl.createTexture()
  if(!program||!texture)return null
  const compile=(type:number,body:string)=>{
    const shader=gl.createShader(type)
    if(!shader)return false
    gl.shaderSource(shader,'#version 300 es\n'+body)
    gl.compileShader(shader)
    gl.attachShader(program,shader)
    gl.deleteShader(shader)
    return true
  }
  compile(gl.VERTEX_SHADER,`
    void main(){
      vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
      gl_Position=vec4(p*2.0-1.0,0.0,1.0);
    }`)
  compile(gl.FRAGMENT_SHADER,`
    precision highp float;
    precision highp int;
    uniform highp usampler2D pixels;
    out vec4 color;
    void main(){
      ivec2 p=ivec2(gl_FragCoord.xy);
      p.y=textureSize(pixels,0).y-1-p.y;
      // Round once for the default RGBA8 drawing buffer. Some drivers
      // truncate or use a half-float intermediate on normalized writes.
      uvec3 rgb=texelFetch(pixels,p,0).rgb;
      color=vec4(vec3((rgb+128u)/257u)/255.0,1.0);
    }`)
  gl.linkProgram(program)
  function close(){
    canvas.removeEventListener('webglcontextlost',onLoss)
    gl!.deleteProgram(program)
    gl!.deleteTexture(texture)
  }
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)){close();return null}
  canvas.addEventListener('webglcontextlost',onLoss)
  gl.useProgram(program)
  gl.disable(gl.DITHER)
  gl.pixelStorei(gl.UNPACK_ALIGNMENT,1)
  gl.bindTexture(gl.TEXTURE_2D,texture)
  for(const filter of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])
    gl.texParameteri(gl.TEXTURE_2D,filter,gl.NEAREST)
  const limit=gl.getParameter(gl.MAX_TEXTURE_SIZE)
  function draw(data:ArrayBuffer,w:number,h:number){
    if(!gl||gl.isContextLost()||Math.max(w,h)>limit||data.byteLength!==w*h*6)return false
    if(canvas.width!==w)canvas.width=w
    if(canvas.height!==h)canvas.height=h
    if(gl.drawingBufferWidth!==w||gl.drawingBufferHeight!==h)return false
    gl.viewport(0,0,w,h)
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB16UI,w,h,0,gl.RGB_INTEGER,gl.UNSIGNED_SHORT,new Uint16Array(data))
    gl.drawArrays(gl.TRIANGLES,0,3)
    return gl.getError()===gl.NO_ERROR&&!gl.isContextLost()
  }
  return {draw,close}
}
