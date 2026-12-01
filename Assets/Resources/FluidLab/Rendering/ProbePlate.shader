Shader "Hidden/FluidLab/ProbePlate"
{
    SubShader
    {
        Tags { "RenderPipeline"="UniversalPipeline" "RenderType"="Opaque" "Queue"="Geometry" }
        Pass
        {
            Tags { "LightMode"="UniversalForward" }
            ZWrite On
            HLSLPROGRAM
            #pragma vertex Vert
            #pragma fragment Frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            float4 Vert(float3 p : POSITION) : SV_POSITION { return TransformObjectToHClip(p); }
            float4 Frag() : SV_Target { return float4(.8,.8,.8,1); }
            ENDHLSL
        }
    }
}
