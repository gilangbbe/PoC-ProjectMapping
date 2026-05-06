using UnityEngine;

/// <summary>
/// Minimal IMGUI overlay that shows the current Memory Drop phase, the
/// seconds remaining in that phase, and the most recent round result.
/// Sits on top of <see cref="DebugOverlay"/> (which shows pipeline FPS /
/// latency); the two are intentionally separate so the operator can disable
/// one without losing the other.
/// </summary>
public class GameHud : MonoBehaviour
{
    public GamePhaseController phaseController;
    public int fontSize = 32;
    public Vector2 anchor = new Vector2(20f, 20f);

    private GUIStyle _phaseStyle;
    private GUIStyle _smallStyle;

    private void OnGUI()
    {
        if (phaseController == null) return;
        if (_phaseStyle == null)
        {
            _phaseStyle = new GUIStyle(GUI.skin.label) { fontSize = fontSize, normal = { textColor = Color.white } };
            _smallStyle = new GUIStyle(GUI.skin.label) { fontSize = fontSize / 2, normal = { textColor = Color.white } };
        }

        float x = anchor.x;
        float y = anchor.y;
        string phase = phaseController.Current.ToString().ToUpperInvariant();
        GUI.Label(new Rect(x, y, 600, fontSize + 8), phase, _phaseStyle);
        y += fontSize + 4;

        if (phaseController.PhaseSecondsRemaining > 0f)
        {
            GUI.Label(new Rect(x, y, 600, fontSize),
                $"t-{phaseController.PhaseSecondsRemaining:F1}s", _smallStyle);
            y += fontSize / 2 + 4;
        }

        if (!string.IsNullOrEmpty(phaseController.LastResultText))
        {
            GUI.Label(new Rect(x, y, 600, fontSize),
                $"Last: {phaseController.LastResultText}", _smallStyle);
        }

        if (phaseController.Current == GamePhaseController.Phase.Idle)
        {
            GUI.Label(new Rect(x, Screen.height - fontSize * 2, 800, fontSize),
                $"Press {phaseController.startRoundKey} to start a round", _smallStyle);
        }
    }
}
