using System;
using UnityEngine;

namespace FluidLab
{
    public sealed class LabPresetCard : ScriptableObject
    {
        public LabPreset experiment;
        public FluidView initialView;
        [Range(-61,61)] public float yaw = -10;
        [Range(8,53)] public float pitch = 19;
        [Range(3.2f,6.2f)] public float distance = 4.45f;

        public static LabPresetCard Load(LabPreset experiment)
        {
            var card = Resources.Load<LabPresetCard>("FluidLab/Presets/"+experiment);
            if (!card || card.experiment != experiment)
                throw new InvalidOperationException("Invalid or missing saved lab preset "+experiment);
            return card;
        }
    }
}
