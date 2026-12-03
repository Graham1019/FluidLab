#ifndef FLUIDLAB_SURFACE_INCLUDED
#define FLUIDLAB_SURFACE_INCLUDED
#include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

StructuredBuffer<float4> _Positions;
StructuredBuffer<float4> _Velocities;
StructuredBuffer<float4> _Diagnostics;
Texture2D<float4> _InputColor;
Texture2D<float> _InputDepth;
Texture2D<float4> _SceneColor;
Texture2D<float> _OpaqueEye;
Texture2D<float> _Front;
Texture2D<float> _Filtered;
Texture2D<float> _Thickness;
Texture2D<float4> _Attributes;
Texture2D<float4> _Normals;
float4 _PixelSize;          // width, height, 1/width, 1/height
float4 _Domain;             // tankMin.xyz, h
float _ParticleRadius;
int _ViewMode;
int _IgnoreOccluder;
float4 _FilterAxis;

struct Pixel { float4 position : SV_POSITION; };
Pixel Triangle(uint vertex : SV_VertexID)
{
    Pixel o;
    o.position = GetFullScreenTriangleVertexPosition(vertex);
    return o;
}

float3 ViewRay(float2 pixel)
{
    float4 clip = ComputeClipSpacePosition(pixel * _PixelSize.zw, UNITY_NEAR_CLIP_VALUE);
    float4 view = mul(UNITY_MATRIX_I_P, clip);
    return normalize(view.xyz / view.w);
}

float3 AtEye(float2 pixel, float eye)
{
    float3 ray = ViewRay(pixel);
    return ray * (eye / -ray.z);
}

float DeviceDepth(float3 vs)
{
    float4 clip = mul(UNITY_MATRIX_P, float4(vs, 1));
    return saturate(clip.z / clip.w); // Metal and D3D use the [0,1] device range
}

float EyeDepth(int2 p) { return LinearEyeDepth(_InputDepth.Load(int3(p, 0)), _ZBufferParams); }

struct SceneCopy { float4 color : SV_Target0; float eye : SV_Target1; };
SceneCopy CopyScene(Pixel i)
{
    int2 p = int2(i.position.xy);
    SceneCopy o;
    o.color = _InputColor.Load(int3(p, 0));
    o.eye = EyeDepth(p);
    return o;
}

struct Splat
{
    float4 position : SV_POSITION;
    nointerpolation float3 center : TEXCOORD0;
    nointerpolation uint id : TEXCOORD1;
};

Splat Quad(uint vertex : SV_VertexID, uint id : SV_InstanceID)
{
    static const float2 corners[6] = {
        float2(-1,-1), float2(1,-1), float2(1,1),
        float2(-1,-1), float2(1,1), float2(-1,1)
    };
    Splat o;
    o.center = TransformWorldToView(_Positions[id].xyz);
    o.id = id;
    float d = -o.center.z;
    float r = _ParticleRadius;
    float2 corner = corners[vertex];
    float2 ndc = corner; // Conservative full viewport when the bounding box crosses the eye.
    if (d > r + 1e-4)
    {
        float2 midpoint = mul(UNITY_MATRIX_P, float4(o.center, 1)).xy / d;
        float2 scale = abs(float2(UNITY_MATRIX_P._m00, UNITY_MATRIX_P._m11));
        float2 extent = scale * (1.0 + abs(o.center.xy)/d) * r/(d-r);
        ndc = midpoint + corner * extent;
    }
    o.position = float4(ndc, 0.5, 1);
    return o;
}

struct Segment { float3 ray; float enter; float leave; };
Segment VisibleSegment(Splat i)
{
    Segment s;
    s.ray = ViewRay(i.position.xy);
    float axis = dot(i.center, s.ray);
    float3 perpendicular = i.center - axis * s.ray;
    float discriminant = _ParticleRadius * _ParticleRadius - dot(perpendicular, perpendicular);
    clip(discriminant);
    float halfChord = sqrt(max(discriminant, 0));
    float axial = -s.ray.z;
    s.enter = max(axis - halfChord, _ProjectionParams.y / axial);
    float opaque = _OpaqueEye.Load(int3(int2(i.position.xy), 0));
    float limit = _IgnoreOccluder == 0 ? opaque : _ProjectionParams.z;
    s.leave = min(axis + halfChord, limit / axial);
    clip(s.leave - s.enter - 1e-6);
    return s;
}

float3 Ramp(float t)
{
    float3 a = lerp(float3(.035,.14,.46), float3(.045,.78,.72), saturate(t*2));
    return lerp(a, float3(1,.42,.07), saturate(t*2-1));
}

struct FrontOutput { float eye : SV_Target0; float4 attribute : SV_Target1; float depth : SV_Depth; };
FrontOutput Nearest(Splat i)
{
    Segment s = VisibleSegment(i);
    float3 hit = s.ray * s.enter;
    FrontOutput o;
    o.eye = -hit.z;
    o.depth = DeviceDepth(hit);
    float3 relative = hit - i.center;
    float3 normal = relative * rsqrt(max(dot(relative, relative), 1e-12));
    float3 color = float3(.08, .52, .78);
    if (_ViewMode == 2) color = Ramp(saturate((_Diagnostics[i.id].x-.65)/.70));
    if (_ViewMode == 3) color = Ramp(length(_Velocities[i.id].xyz)/3);
    if (_ViewMode == 4) color = Ramp(_Diagnostics[i.id].y/45);
    if (_ViewMode == 5)
    {
        uint3 cell = (uint3)max(floor((_Positions[i.id].xyz-_Domain.xyz)/_Domain.w), 0);
        uint hash = cell.x*73856093u ^ cell.y*19349663u ^ cell.z*83492791u;
        color = Ramp(float(hash % 257u)/256);
    }
    o.attribute = float4(color * (.45 + .55*saturate(dot(normal, normalize(float3(-.44,.7,.6))))), 1);
    return o;
}

float Chord(Splat i) : SV_Target
{
    Segment s = VisibleSegment(i);
    return s.leave - s.enter;
}

bool InBounds(int2 p) { return all(p >= 0) && all(p < int2(_PixelSize.xy)); }
float DepthTolerance() { return max(1e-4, .7 * _ParticleRadius); }

float Smooth(Pixel i) : SV_Target
{
    int2 p = int2(i.position.xy);
    float center = _Filtered.Load(int3(p, 0));
    if (center <= 0) return 0;
    float sum = center, total = 1;
    [unroll] for (int offset = -3; offset <= 3; ++offset)
    {
        if (offset == 0) continue;
        int2 q = p + int2(_FilterAxis.xy)*offset;
        if (!InBounds(q)) continue;
        float z = _Filtered.Load(int3(q, 0));
        float distance = abs(z - center)/DepthTolerance();
        if (z <= 0 || distance >= 1) continue;
        float w = exp(-.22 * offset*offset - 3 * distance*distance);
        sum += w*z;
        total += w;
    }
    float result = sum / total;
    float opaque = _OpaqueEye.Load(int3(p, 0));
    return result < opaque ? result : center;
}

float3 Difference(int2 center, int2 axis, float z)
{
    int2 a = center - axis, b = center + axis;
    float za = 0, zb = 0;
    if (InBounds(a)) za = _Filtered.Load(int3(a,0));
    if (InBounds(b)) zb = _Filtered.Load(int3(b,0));
    bool va = za > 0 && abs(za-z) < DepthTolerance();
    bool vb = zb > 0 && abs(zb-z) < DepthTolerance();
    float3 current = AtEye(center+.5,z);
    bool usePrevious = va && (!vb || abs(za-z) < abs(zb-z));
    int2 neighbor = usePrevious ? a : b;
    float depth = usePrevious ? za : (vb ? zb : z);
    float3 difference = AtEye(neighbor+.5,depth) - current;
    return usePrevious ? -difference : difference;
}

float4 NormalAt(Pixel i) : SV_Target
{
    int2 p = int2(i.position.xy);
    float z = _Filtered.Load(int3(p, 0));
    if (z <= 0) return 0;
    float3 n = cross(Difference(p,int2(1,0),z), Difference(p,int2(0,1),z));
    float3 toEye = -ViewRay(i.position.xy);
    float l2 = dot(n,n);
    n = l2 > 1e-16 ? n * rsqrt(max(l2,1e-16)) : toEye;
    if (dot(n, toEye) < 0) n = -n;
    return float4(n, 1);
}

float3 Environment(float3 reflectedWS)
{
    float sky = smoothstep(-.2,.82,reflectedWS.y);
    float sun = pow(saturate(dot(reflectedWS, normalize(float3(-.6,.65,.4)))),54);
    return lerp(float3(.065,.095,.115),float3(.57,.77,.92),sky) + 1.65*sun;
}

struct Composited { float4 color : SV_Target; float depth : SV_Depth; };
Composited Composite(Pixel i)
{
    int2 p = int2(i.position.xy);
    float raw = _Front.Load(int3(p, 0));
    clip(raw-1e-6);
    float z = _Filtered.Load(int3(p,0));
    bool debugParticles = _ViewMode >= 1 && _ViewMode <= 5;
    if (debugParticles) z = raw;
    float3 pos = AtEye(i.position.xy,z);
    float3 normal = _Normals.Load(int3(p,0)).xyz;
    float t = _Thickness.Load(int3(p,0));
    // Project the optical deflection through the same GPU projection as the geometry.
    // Clamp length in UV space; sample a single verified texel to avoid foreground bilinear bleed.
    float2 uv = i.position.xy * _PixelSize.zw;
    float2 shift = ComputeNormalizedDeviceCoordinates(pos-normal*min(.08,t*.055),UNITY_MATRIX_P)-uv;
    shift *= min(1, .025/max(length(shift),1e-6));
    int2 candidate = int2(floor((uv+shift) * _PixelSize.xy));
    int2 sampleAt = p;
    if (InBounds(candidate) && _OpaqueEye.Load(int3(clamp(candidate,0,int2(_PixelSize.xy)-1),0)) > z + .001)
        sampleAt = candidate;
    float3 background = _SceneColor.Load(int3(sampleAt,0)).rgb;
    float3 transmittance = exp(-float3(1.5,.49,.24)*t);
    float3 transmitted = lerp(float3(.022,.17,.20),background,transmittance);
    float3 ray = normalize(pos);
    float fresnel = .02037 + .97963 * pow(1-saturate(dot(normal,-ray)),5);
    float3 reflected = mul((float3x3)UNITY_MATRIX_I_V, reflect(ray,normal));
    float3 water = lerp(transmitted,Environment(reflected),fresnel);
    if (debugParticles) water = _Attributes.Load(int3(p,0)).rgb;
    if (_ViewMode == 6) water = Ramp(1-exp(-z*.36));
    if (_ViewMode == 7) water = Ramp(1-exp(-t));
    if (_ViewMode == 8) water = .5+.5*normal;
    Composited o;
    o.color = float4(water,1);
    o.depth = DeviceDepth(pos);
    return o;
}

struct Measurement { float4 metric : SV_Target0; float4 appearance : SV_Target1; };
Measurement Measure(Pixel i)
{
    int3 p = int3(int2(i.position.xy),0);
    Measurement o;
    o.metric = float4(_Front.Load(p),_Thickness.Load(p),EyeDepth(p.xy),_OpaqueEye.Load(p));
    float3 finalColor = _InputColor.Load(p).rgb;
    float3 diff = abs(finalColor-_SceneColor.Load(p).rgb);
    o.appearance = float4(_Filtered.Load(p),max(max(diff.r,diff.g),diff.b),finalColor.r,_Normals.Load(p).z);
    return o;
}
#endif
