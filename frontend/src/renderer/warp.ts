/**
 * Pass 2: for every output device pixel p, sample the table texture at H⁻¹·p.
 * Exact projective (keystone) correction in one draw call; everything outside the
 * calibrated table rectangle is black. Handles WebGL context loss by re-init.
 * Fallback without WebGL2: 2D affine draw (exact only for affine profiles).
 */
import type { Mat3 } from '../calibration/geometry';

const VS = `#version 300 es
in vec2 a;
void main() { gl_Position = vec4(a, 0.0, 1.0); }`;

const FS = `#version 300 es
precision highp float;
uniform sampler2D tex;
uniform mat3 projToTable;
uniform vec2 tableSize;
uniform float outH;
out vec4 o;
void main() {
  vec2 p = vec2(gl_FragCoord.x, outH - gl_FragCoord.y);
  vec3 t = projToTable * vec3(p, 1.0);
  if (t.z <= 0.0) { o = vec4(0.0, 0.0, 0.0, 1.0); return; }
  vec2 uv = (t.xy / t.z) / tableSize;
  if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) { o = vec4(0.0, 0.0, 0.0, 1.0); return; }
  o = texture(tex, uv);
}`;

export class Warp {
  private gl: WebGL2RenderingContext | null = null;
  private prog: WebGLProgram | null = null;
  private tex: WebGLTexture | null = null;
  private ctx2d: CanvasRenderingContext2D | null = null;
  readonly mode: 'webgl2' | 'canvas2d';
  private canvas: HTMLCanvasElement;

  private readonly onRestored?: () => void;
  private readonly onLost = (e: Event) => e.preventDefault(); // lets the browser restore the context
  private readonly onRestoredEvt = () => {
    this.init();
    this.onRestored?.(); // GPU resources are new and empty: the owner must draw the current frame again
  };

  /** onRestored: called after a lost context was restored; redraw the last state (audit А-10). */
  constructor(canvas: HTMLCanvasElement, onRestored?: () => void) {
    this.canvas = canvas;
    this.onRestored = onRestored;
    const gl = canvas.getContext('webgl2', { antialias: false, preserveDrawingBuffer: true });
    if (gl) {
      this.mode = 'webgl2';
      this.gl = gl;
      this.init();
      canvas.addEventListener('webglcontextlost', this.onLost);
      canvas.addEventListener('webglcontextrestored', this.onRestoredEvt);
    } else {
      this.mode = 'canvas2d';
      this.ctx2d = canvas.getContext('2d');
    }
  }

  /** Release listeners and GPU objects (component unmount). */
  dispose() {
    this.canvas.removeEventListener('webglcontextlost', this.onLost);
    this.canvas.removeEventListener('webglcontextrestored', this.onRestoredEvt);
    const gl = this.gl;
    if (gl && !gl.isContextLost()) {
      if (this.tex) gl.deleteTexture(this.tex);
      if (this.prog) gl.deleteProgram(this.prog);
    }
    this.tex = null;
    this.prog = null;
  }

  private init() {
    const gl = this.gl!;
    const sh = (type: number, src: string) => {
      const s = gl.createShader(type)!;
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? 'shader');
      return s;
    };
    const p = gl.createProgram()!;
    gl.attachShader(p, sh(gl.VERTEX_SHADER, VS));
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(p);
    this.prog = p;
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(p, 'a');
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    this.tex = gl.createTexture();
  }

  /** projToTable: output device px → table mm. Null = invalid geometry → black output, no crash. */
  draw(table: HTMLCanvasElement, projToTable: Mat3 | null, tableW: number, tableH: number, tableToProj: Mat3 | null) {
    const { width, height } = this.canvas;
    if (this.gl) {
      const gl = this.gl;
      if (gl.isContextLost() || !this.prog) return;
      gl.viewport(0, 0, width, height);
      gl.clearColor(0, 0, 0, 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
      if (!projToTable) return;
      gl.useProgram(this.prog);
      gl.bindTexture(gl.TEXTURE_2D, this.tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, table);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.uniformMatrix3fv(gl.getUniformLocation(this.prog, 'projToTable'), true, projToTable as unknown as number[]);
      gl.uniform2f(gl.getUniformLocation(this.prog, 'tableSize'), tableW, tableH);
      gl.uniform1f(gl.getUniformLocation(this.prog, 'outH'), height);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    } else if (this.ctx2d) {
      const c = this.ctx2d;
      c.setTransform(1, 0, 0, 1, 0, 0);
      c.fillStyle = '#000';
      c.fillRect(0, 0, width, height);
      if (!tableToProj) return;
      const H = tableToProj, sx = tableW / table.width, sy = tableH / table.height;
      c.setTransform(H[0] * sx, H[3] * sx, H[1] * sy, H[4] * sy, H[2], H[5]);
      c.drawImage(table, 0, 0);
    }
  }
}
