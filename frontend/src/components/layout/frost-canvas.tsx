"use client";

// A faceted ice surface behind the header (raw WebGL, no library). Decoration only: it
// starts when the browser is idle, pauses when the tab is hidden or the header is off
// screen, and draws one still frame for reduced motion. Without WebGL the navy stays.
import { useEffect, useRef } from "react";

const VERT = "attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";

// The colour never goes above CAP, so the header text keeps its contrast
// (nav text 8.8:1 and white 13.2:1 over the brightest pixel).
const FRAG = `
precision mediump float;
uniform float uTime;uniform vec2 uLight;uniform float uCell;
const vec3 CAP=vec3(.121,.188,.29);
vec2 h2(vec2 p){p=vec2(dot(p,vec2(127.1,311.7)),dot(p,vec2(269.5,183.3)));return fract(sin(p)*43758.5453);}
void main(){
  vec2 uv=gl_FragCoord.xy/uCell;uv.x+=uTime*.06;
  vec2 g=floor(uv),f=fract(uv);float d1=9.,d2=9.;vec2 id=vec2(0.);
  for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){
    vec2 o=vec2(float(x),float(y));vec2 h=h2(g+o);
    vec2 r=o+.5+.32*sin(uTime*.25+6.2831*h)-f;float d=dot(r,r);
    if(d<d1){d2=d1;d1=d;id=g+o;}else if(d<d2){d2=d;}
  }
  vec2 h=h2(id);vec3 n=normalize(vec3(h*2.-1.,1.7));vec3 l=normalize(vec3(uLight,1.1));
  float diff=clamp(dot(n,l),0.,1.);float spec=pow(max(0.,reflect(-l,n).z),18.);
  float edge=1.-smoothstep(0.,.05,sqrt(d2)-sqrt(d1));
  vec3 col=mix(vec3(.043,.078,.137),CAP*.94,diff*diff);
  col+=spec*vec3(.32,.40,.52)+edge*vec3(.12,.09,.04)*(.35+diff);
  gl_FragColor=vec4(min(col,CAP),1.);
}`;

const SCALE = 0.5; // a soft surface: half resolution is enough
const CELL = 26; // facet size in CSS pixels

export function FrostCanvas() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    // A test DOM has no matchMedia and no WebGL: keep the navy background.
    if (!canvas || typeof window.matchMedia !== "function") return;

    const gl = canvas.getContext("webgl", {
      alpha: false,
      antialias: false,
      powerPreference: "low-power",
    });
    if (!gl) return;

    const compile = (type: number, source: string) => {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      return shader;
    };
    const program = gl.createProgram()!;
    gl.attachShader(program, compile(gl.VERTEX_SHADER, VERT));
    gl.attachShader(program, compile(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return;
    gl.useProgram(program);

    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const position = gl.getAttribLocation(program, "p");
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
    const uTime = gl.getUniformLocation(program, "uTime");
    const uLight = gl.getUniformLocation(program, "uLight");
    const uCell = gl.getUniformLocation(program, "uCell");

    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const header = canvas.parentElement;
    let light = [0.35, 0.25];
    let target = [0.35, 0.25];
    let visible = true;
    let stopped = false;
    let last = 0;
    let frame = 0;
    const start = performance.now();

    function draw(now: number) {
      frame = 0;
      if (stopped || !visible || document.hidden) return;
      const still = motion.matches;

      if (still || now - last >= 33) { // about 30 frames per second
        last = now;
        light = [light[0] + (target[0] - light[0]) * 0.06, light[1] + (target[1] - light[1]) * 0.06];

        const w = Math.max(1, Math.round(canvas!.clientWidth * SCALE));
        const h = Math.max(1, Math.round(canvas!.clientHeight * SCALE));
        if (canvas!.width !== w || canvas!.height !== h) {
          canvas!.width = w;
          canvas!.height = h;
          gl!.viewport(0, 0, w, h);
        }

        gl!.uniform1f(uTime, still ? 24 : (now - start) / 1000);
        gl!.uniform2f(uLight, still ? 0.3 : light[0], still ? 0.2 : light[1]);
        gl!.uniform1f(uCell, CELL * SCALE);
        gl!.drawArrays(gl!.TRIANGLES, 0, 3);
        if (still) return; // reduced motion: one still frame, no loop
      }
      frame = requestAnimationFrame(draw);
    }

    const wake = () => {
      if (!frame && !stopped) frame = requestAnimationFrame(draw);
    };
    const follow = (e: PointerEvent) => {
      const r = header!.getBoundingClientRect();
      target = [((e.clientX - r.left) / r.width) * 1.8 - 0.9, 0.7 - ((e.clientY - r.top) / r.height) * 1.2];
    };

    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) wake();
    });
    observer.observe(canvas);
    motion.addEventListener("change", wake);
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("resize", wake, { passive: true });
    header?.addEventListener("pointermove", follow, { passive: true });

    const idle = window.requestIdleCallback
      ? window.requestIdleCallback(wake, { timeout: 1500 })
      : window.setTimeout(wake, 300);

    return () => {
      stopped = true;
      if (frame) cancelAnimationFrame(frame);
      if (window.cancelIdleCallback) window.cancelIdleCallback(idle);
      else window.clearTimeout(idle);
      observer.disconnect();
      motion.removeEventListener("change", wake);
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("resize", wake);
      header?.removeEventListener("pointermove", follow);
      // The context is not released on purpose: React may run this effect again on the
      // same canvas (development Strict Mode), and a released context cannot draw again.
    };
  }, []);

  return (
    <canvas
      ref={ref}
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 -z-10 block size-full"
    />
  );
}
