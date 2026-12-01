using System;
using UnityEngine;

namespace FluidLab
{
    [DefaultExecutionOrder(100)]
    [RequireComponent(typeof(SimulationDriver))]
    public sealed class LabController : MonoBehaviour
    {
        public Camera LabCamera { get; private set; }
        public SimulationDriver Driver { get; private set; }
        public bool HidePanel { get; set; }
        public bool InputEnabled { get; set; } = true;
        public bool PointerCaptured => drag != Gesture.None;
        Transform sphere, box, gate;
        readonly System.Collections.Generic.List<Material> materials = new();
        readonly string[] presets = { "Dam Break", "Stir", "Inspect" };
        readonly int[] tiers = { 4096, 16384, 32768 };
        readonly string[] views = Enum.GetNames(typeof(FluidView));
        readonly Vector3 focus = new Vector3(0, .56f, 0);
        float yaw, pitch, distance;
        bool diagnostics;
        Vector2 scroll;
        Rect panel;
        Plane dragPlane;
        Vector3 grabOffset, lastMouse;
        enum Gesture { None, Orbit, Obstacle }
        Gesture drag;

        void Awake()
        {
            Driver = GetComponent<SimulationDriver>();
            LabCamera = Camera.main;
            if (LabCamera == null) throw new InvalidOperationException("FluidLab requires the scene's tagged perspective camera.");
            HomeCamera();
            var stage = new GameObject("Wet bench").transform;
            stage.SetParent(transform, false);
            var board = MakeMaterial("FluidLab/Bench", new Color(.27f,.38f,.42f));
            var wall = MakeMaterial("FluidLab/Bench", new Color(.15f,.22f,.26f));
            var orange = MakeMaterial("FluidLab/Bench", new Color(.94f,.37f,.11f));
            var metal = MakeMaterial("FluidLab/Bench", new Color(.55f,.62f,.57f));
            board.SetFloat("_Checker", 1);
            Block("Graduated floor", PrimitiveType.Cube, new Vector3(0,-.045f,0), new Vector3(3.31f,.09f,1.71f), board, stage);
            Block("Rear wall", PrimitiveType.Cube, new Vector3(0,.89f,.837f),new Vector3(3.32f,1.85f,.074f), wall, stage);
            Block("Low end rim L", PrimitiveType.Cube, new Vector3(-1.632f,.09f,0),new Vector3(.064f,.18f,1.68f), wall, stage);
            Block("Low end rim R", PrimitiveType.Cube, new Vector3(1.632f,.09f,0),new Vector3(.064f,.18f,1.68f), wall, stage);
            sphere = Block("Sphere probe", PrimitiveType.Sphere, Vector3.zero, Vector3.one, orange, stage);
            box = Block("Box probe", PrimitiveType.Cube, Vector3.zero, Vector3.one, orange, stage);
            gate = Block("Sluice", PrimitiveType.Cube, Vector3.zero, Vector3.one, metal, stage);
        }

        Material MakeMaterial(string resource, Color color)
        {
            var shader = Resources.Load<Shader>(resource);
            if (shader == null) throw new InvalidOperationException("Missing lab shader " + resource);
            var mat = new Material(shader);
            mat.SetColor("_BaseColor", color);
            materials.Add(mat);
            return mat;
        }

        static Transform Block(string label, PrimitiveType primitive, Vector3 position, Vector3 scale, Material mat, Transform parent)
        {
            var go = GameObject.CreatePrimitive(primitive);
            go.name = label;
            go.transform.SetParent(parent, false);
            go.transform.position = position;
            go.transform.localScale = scale;
            // Explicit types keep the primitive components available to stripped Players.
            if (!go.GetComponent<MeshFilter>().sharedMesh) throw new InvalidOperationException("Missing primitive mesh");
            go.GetComponent<MeshRenderer>().sharedMaterial = mat;
            Collider collider = primitive == PrimitiveType.Sphere
                ? go.GetComponent<SphereCollider>() : go.GetComponent<BoxCollider>();
            collider.enabled = false;
            Destroy(collider);
            return go.transform;
        }

        public void HomeCamera()
        {
            var preset = LabPresetCard.Load(Driver.Preset);
            yaw = preset.yaw; pitch = preset.pitch; distance = preset.distance;
            ApplyCamera();
        }

        void ApplyCamera()
        {
            var rotation = Quaternion.Euler(pitch, yaw, 0);
            LabCamera.transform.SetPositionAndRotation(focus - rotation * Vector3.forward * distance, rotation);
        }

        public void Select(LabPreset preset, int count)
        {
            drag = Gesture.None;
            var card = LabPresetCard.Load(preset);
            Driver.ResetSimulation(card.experiment,count);
            FluidSurfaceFeature.View = card.initialView;
            HomeCamera();
            SyncGeometry();
        }

        void LateUpdate()
        {
            if (Driver.ParticleCount == 0) return;
            SyncGeometry();
        }

        void SyncGeometry()
        {
            bool round = Driver.Shape == ObstacleShape.Sphere;
            sphere.gameObject.SetActive(round);
            box.gameObject.SetActive(!round);
            sphere.position = box.position = Driver.ObstaclePosition;
            sphere.localScale = Vector3.one * (Driver.ObstacleRadius * 2);
            box.localScale = Driver.ObstacleHalfSize * 2;
            var hi = Driver.TankMax;
            var lo = Driver.TankMin;
            float height = hi.y-lo.y;
            gate.gameObject.SetActive(Driver.Preset == LabPreset.DamBreak && Driver.GateBottom < hi.y);
            gate.position = new Vector3(Driver.GateX,Driver.GateBottom+height*.5f,0);
            gate.localScale = new Vector3(2*Driver.GateHalfWidth,height,hi.z-lo.z);
        }

        void Update()
        {
            if (!InputEnabled || Driver.ParticleCount == 0) return;
            if (Input.GetKeyDown(KeyCode.F1)) HidePanel = !HidePanel;
            if (!PointerOverPanel(Input.mousePosition))
            {
                if (Input.GetKeyDown(KeyCode.Space)) Driver.Paused = !Driver.Paused;
                if (Input.GetKeyDown(KeyCode.Period) && Driver.Paused) Driver.StepOnce();
                if (Input.GetKeyDown(KeyCode.R)) Select(Driver.Preset, Driver.ParticleCount);
                if (Input.GetKeyDown(KeyCode.G) && Driver.Preset == LabPreset.DamBreak) Driver.OpenGate();
                if (drag == Gesture.None)
                {
                    float turn = (Input.GetKey(KeyCode.RightArrow) ? 1 : 0) - (Input.GetKey(KeyCode.LeftArrow) ? 1 : 0);
                    float tilt = (Input.GetKey(KeyCode.UpArrow) ? 1 : 0) - (Input.GetKey(KeyCode.DownArrow) ? 1 : 0);
                    if (turn != 0 || tilt != 0)
                    {
                        float degrees = 48 * Mathf.Min(Time.unscaledDeltaTime,.05f);
                        yaw = Mathf.Clamp(yaw+turn*degrees,-61,61);
                        pitch = Mathf.Clamp(pitch+tilt*degrees,8,53);
                        ApplyCamera();
                    }
                    if (Input.GetKeyDown(KeyCode.Home)) HomeCamera();
                }
            }
            RoutePointer(Input.mousePosition, Input.GetMouseButtonDown(0), Input.GetMouseButtonDown(1),
                Input.GetMouseButton(0), Input.GetMouseButton(1), Input.mouseScrollDelta.y);
        }

        public void RoutePointer(Vector3 mouse, bool leftDown, bool rightDown, bool leftHeld, bool rightHeld, float wheel)
        {
            bool overPanel = PointerOverPanel(mouse);
            if (drag == Gesture.Obstacle && !leftHeld || drag == Gesture.Orbit && !rightHeld) drag = Gesture.None;
            if (drag == Gesture.None && overPanel) return;
            Ray ray = LabCamera.ScreenPointToRay(mouse);
            if (leftDown && drag == Gesture.None && HitProbe(ray))
            {
                dragPlane = new Plane(-LabCamera.transform.forward, Driver.ObstaclePosition);
                if (dragPlane.Raycast(ray,out var along))
                {
                    grabOffset = Driver.ObstaclePosition-ray.GetPoint(along);
                    drag = Gesture.Obstacle;
                }
            }
            if (rightDown && drag == Gesture.None) { drag = Gesture.Orbit; lastMouse = mouse; }
            if (drag == Gesture.Obstacle && dragPlane.Raycast(ray, out var at))
                Driver.SetObstacleTarget(ray.GetPoint(at)+grabOffset);
            if (drag == Gesture.Orbit)
            {
                var movement = mouse-lastMouse;
                yaw = Mathf.Clamp(yaw+movement.x*.18f,-61,61);
                pitch = Mathf.Clamp(pitch-movement.y*.15f,8,53);
                ApplyCamera();
            }
            if (drag == Gesture.None && Mathf.Abs(wheel) > 0)
            {
                distance = Mathf.Clamp(distance-wheel*.22f,3.2f,6.2f);
                ApplyCamera();
            }
            lastMouse = mouse;
        }

        bool PointerOverPanel(Vector3 mouse) => !HidePanel && PanelRect().Contains(new Vector2(mouse.x,Screen.height-mouse.y));

        bool HitProbe(Ray ray)
        {
            var center = Driver.ObstaclePosition;
            if (Driver.Shape == ObstacleShape.Box)
                return new Bounds(center,Driver.ObstacleHalfSize*2).IntersectRay(ray);
            var t = Vector3.Dot(center-ray.origin,ray.direction);
            return t >= 0 && (ray.GetPoint(t)-center).sqrMagnitude <= Driver.ObstacleRadius*Driver.ObstacleRadius;
        }

        Rect PanelRect() => new Rect(12,12,Mathf.Min(270,Screen.width-24),Mathf.Min(diagnostics ? 560 : 490,Screen.height-24));

        void OnGUI()
        {
            if (HidePanel || Driver == null) return;
            if (Driver.ParticleCount == 0)
            {
                GUI.Box(PanelRect(),Driver.Issue ?? "Initializing GPU buffers…");
                return;
            }
            panel = PanelRect();
            if (Event.current.isKey && !panel.Contains(Event.current.mousePosition)) return;
            GUILayout.BeginArea(panel, GUI.skin.box);
            scroll = GUILayout.BeginScrollView(scroll);
            GUILayout.Label("<b>FluidLab</b>   /   Water bench");
            int preset = GUILayout.Toolbar((int)Driver.Preset,presets);
            if (preset != (int)Driver.Preset) Select((LabPreset)preset,Driver.ParticleCount);
            GUILayout.BeginHorizontal();
            if (GUILayout.Button(Driver.Paused ? "Run" : "Pause")) Driver.Paused = !Driver.Paused;
            GUI.enabled = Driver.Paused;
            if (GUILayout.Button("Step")) Driver.StepOnce();
            GUI.enabled = true;
            if (GUILayout.Button("Reset")) Select(Driver.Preset,Driver.ParticleCount);
            GUILayout.EndHorizontal();
            if (Driver.Preset == LabPreset.DamBreak && GUILayout.Button("Raise gate    G")) Driver.OpenGate();
            GUILayout.Label("Particles");
            int tier = Array.IndexOf(tiers,Driver.ParticleCount);
            int pick = GUILayout.Toolbar(tier,new[] {"4,096","16,384","32,768"});
            if (pick != tier) Select(Driver.Preset,tiers[pick]);
            GUILayout.Label("View");
            FluidSurfaceFeature.View = (FluidView)GUILayout.SelectionGrid((int)FluidSurfaceFeature.View,views,3);
            GUILayout.Label("Drag probe");
            int shape = GUILayout.Toolbar((int)Driver.Shape,new[] {"Sphere","Box"});
            if (shape != (int)Driver.Shape) Driver.SetObstacleShape((ObstacleShape)shape);
            GUILayout.Label("Left drag probe   ·   Right drag orbit\nWheel zoom   ·   Arrows orbit   ·   F1 panel");
            diagnostics = GUILayout.Toggle(diagnostics,"Diagnostics");
            if (diagnostics)
            {
                GUILayout.Label($"Tick {Driver.Tick}    Dropped {Driver.DroppedTime:F3} s\nh {Driver.SupportRadius:F3} m   ·   {SystemInfo.graphicsDeviceType}");
                GUILayout.Label($"GPU buffers {Driver.BufferBytes/1048576.0:F2} MiB   ·   Safety caps {Driver.SafetyClamps}\nDrag limits {Driver.DragLimitedSubsteps}   ·   Grid errors {Driver.InvalidGridInputs+Driver.InvalidPositions+Driver.ScatterErrors}");
                if (!string.IsNullOrEmpty(Driver.Issue)) GUILayout.Label(Driver.Issue);
                GUILayout.Label($"Jacobi iterations   {Driver.Iterations}");
                Driver.Iterations = Mathf.RoundToInt(GUILayout.HorizontalSlider(Driver.Iterations,1,8));
                GUILayout.Label($"Gravity   {Driver.GravityScale:F2} ×");
                Driver.GravityScale = GUILayout.HorizontalSlider(Driver.GravityScale,0,2);
            }
            GUILayout.EndScrollView();
            GUILayout.EndArea();
        }

        void OnDestroy() { foreach (var material in materials) Destroy(material); }
    }
}
