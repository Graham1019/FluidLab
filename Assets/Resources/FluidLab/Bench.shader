Shader "FluidLab/Graduated bench"
{
 Properties { _BaseColor("Surface",Color)=(.3,.4,.45,1) _Checker("Measuring grid",Float)=0 }
 SubShader
 {
  Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="Opaque" }
  HLSLINCLUDE
  #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
  CBUFFER_START(UnityPerMaterial)
  float4 _BaseColor;
  float _Checker;
  CBUFFER_END
  struct Attributes { float3 positionOS : POSITION; float3 normalOS : NORMAL; };
  struct Varyings { float4 pos : SV_POSITION; float3 world : TEXCOORD0; float3 normal : TEXCOORD1; };
  Varyings vert(Attributes v)
  {
      Varyings o;
      o.world=TransformObjectToWorld(v.positionOS);
      o.pos=TransformWorldToHClip(o.world);
      o.normal=TransformObjectToWorldNormal(v.normalOS);
      return o;
  }
  ENDHLSL
  Pass
  {
   Tags { "LightMode"="UniversalForward" }
   HLSLPROGRAM
   #pragma vertex vert
   #pragma fragment frag
   float4 frag(Varyings i) : SV_Target
   {
       float2 xy=i.world.xz*5;
       float checker=fmod(abs(floor(xy.x)+floor(xy.y)),2);
       float2 edge=abs(frac(xy+.5)-.5)/max(fwidth(xy),.0001);
       float gridLine=1-saturate(min(edge.x,edge.y));
       float graduated=lerp(lerp(.52,1.15,checker),.28,gridLine);
       float side=.38+.72*saturate(dot(normalize(i.normal),normalize(float3(-.65,.87,-.5))));
       return float4(_BaseColor.rgb*lerp(1,graduated,_Checker)*side,1);
   }
   ENDHLSL
  }
  Pass
  {
   Tags { "LightMode"="DepthOnly" }
   ZWrite On ColorMask 0
   HLSLPROGRAM
   #pragma vertex vert
   #pragma fragment fragDepth
   half4 fragDepth(Varyings i) : SV_Target {return 0;}
   ENDHLSL
  }
 }
}
