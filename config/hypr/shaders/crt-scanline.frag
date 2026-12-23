#version 300 es
precision highp float;
in vec2 v_texcoord;
uniform sampler2D tex;
uniform float time;
out vec4 fragColor;

float fx_hash(float n) { return fract(sin(n) * 43758.5453123); }

void main() {
    vec2 uv = v_texcoord;
    vec2 centered = uv - vec2(0.5);
    float baseAberr = 0.0008 * 5.0 * length(centered) * 2.0;
    vec2 baseDir = length(centered) > 0.0001 ? normalize(centered) : vec2(0.0);
    vec2 baseOffset = baseDir * baseAberr;

    float pulseAberr = 0.0;
    float bandY = floor(uv.y * 40.0);
    float bandSeed = bandY + floor(mod(time, 1000.0) * 20.0);
    float bandActive = step(0.55, fx_hash(bandSeed * 3.331));
    float jitterX = (fx_hash(bandSeed * 12.9898) - 0.5) * pulseAberr * 14.0 * bandActive;
    vec2 shakeUV = vec2(uv.x + jitterX, uv.y);
    vec2 pulseOffset = vec2(pulseAberr * 0.8, 0.0);

    vec2 rUv = clamp(shakeUV - baseOffset - pulseOffset, 0.0, 1.0);
    vec2 gUv = clamp(shakeUV, 0.0, 1.0);
    vec2 bUv = clamp(shakeUV + baseOffset + pulseOffset, 0.0, 1.0);

    float r = texture(tex, rUv).r;
    float g = texture(tex, gUv).g;
    float b = texture(tex, bUv).b;
    float a = texture(tex, gUv).a;

    float scan = 0.8500 + 0.1500 * sin(uv.y * 900.0);
    fragColor = vec4(vec3(r, g, b) * scan, a);
}
