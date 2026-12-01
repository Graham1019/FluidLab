Shader "Hidden/FluidLab/Surface"
{
    SubShader
    {
        Tags { "RenderPipeline" = "UniversalPipeline" }
        Cull Off
        Pass
        {
            Name "Snapshot"
            ZTest Always ZWrite Off
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Triangle
            #pragma fragment CopyScene
            #include "Surface.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "Front"
            ZTest LEqual ZWrite On
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Quad
            #pragma fragment Nearest
            #include "Surface.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "Thickness"
            ZTest Always ZWrite Off Blend One One
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Quad
            #pragma fragment Chord
            #include "Surface.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "Bilateral"
            ZTest Always ZWrite Off
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Triangle
            #pragma fragment Smooth
            #include "Surface.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "Normals"
            ZTest Always ZWrite Off
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Triangle
            #pragma fragment NormalAt
            #include "Surface.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "Composite"
            ZTest LEqual ZWrite On
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Triangle
            #pragma fragment Composite
            #include "Surface.hlsl"
            ENDHLSL
        }
        Pass
        {
            Name "Probe"
            ZTest Always ZWrite Off
            HLSLPROGRAM
            #pragma target 4.5
            #pragma vertex Triangle
            #pragma fragment Measure
            #include "Surface.hlsl"
            ENDHLSL
        }
    }
}
