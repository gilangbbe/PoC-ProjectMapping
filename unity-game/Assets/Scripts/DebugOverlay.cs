using System.Text;
using UnityEngine;

/// <summary>
/// On-screen HUD showing the most recent frame id, end-to-end latency, FPS,
/// and live object count. Attach to any GameObject in the scene with a
/// reference to <see cref="GameMapState"/>.
/// </summary>
public class DebugOverlay : MonoBehaviour
{
    public GameMapState state;

    [Tooltip("Approximate seconds over which to compute display FPS.")]
    public float fpsWindowSeconds = 1.0f;

    private GUIStyle _style;
    private float _lastTimestampMs;
    private float _displayFps;
    private float _fpsAccum;
    private int _fpsFrames;
    private float _fpsTimer;

    private void OnEnable()
    {
        if (state != null) state.OnMapUpdated += OnMapUpdated;
    }

    private void OnDisable()
    {
        if (state != null) state.OnMapUpdated -= OnMapUpdated;
    }

    private void OnMapUpdated(GameMapUpdate update)
    {
        _fpsFrames++;
    }

    private void Update()
    {
        _fpsTimer += Time.unscaledDeltaTime;
        if (_fpsTimer >= fpsWindowSeconds)
        {
            _displayFps = _fpsFrames / _fpsTimer;
            _fpsFrames = 0;
            _fpsTimer = 0f;
        }
    }

    private void OnGUI()
    {
        if (_style == null)
        {
            _style = new GUIStyle(GUI.skin.label)
            {
                fontSize = 16,
                normal = { textColor = Color.white },
            };
        }
        var sb = new StringBuilder();
        if (state == null || state.Latest == null)
        {
            sb.AppendLine("VisionMap: <waiting for first message>");
        }
        else
        {
            var u = state.Latest;
            sb.AppendLine($"frame_id: {u.frame_id}  map_id: {u.map_id}");
            sb.AppendLine($"objects: {(u.objects == null ? 0 : u.objects.Length)}  removed: {(u.removed_object_ids == null ? 0 : u.removed_object_ids.Length)}");
            sb.AppendLine($"latency total: {u.latency.total_estimated_ms:F1} ms (inf {u.latency.inference_ms:F1} | post {u.latency.postprocess_ms:F1} | cap {u.latency.capture_to_receive_ms:F1})");
            sb.AppendLine($"recv FPS: {_displayFps:F1}  source: {u.source.camera_width}x{u.source.camera_height} -> {u.source.projector_width}x{u.source.projector_height}");
        }
        GUI.Box(new Rect(10, 10, 480, 110), GUIContent.none);
        GUI.Label(new Rect(20, 16, 460, 100), sb.ToString(), _style);
    }
}
