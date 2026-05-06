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
    [Tooltip("Optional. If assigned, win/miss/streak/round are shown.")]
    public ScoreKeeper scoreKeeper;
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
            y += fontSize / 2 + 4;
        }

        // -- Score block (top-right) --
        if (scoreKeeper != null)
        {
            float rx = Screen.width - 320f;
            float ry = anchor.y;
            GUI.Label(new Rect(rx, ry, 300, fontSize),
                $"Round {scoreKeeper.Round}", _phaseStyle);
            ry += fontSize + 4;
            GUI.Label(new Rect(rx, ry, 300, fontSize),
                $"W {scoreKeeper.Wins}  M {scoreKeeper.Misses}", _smallStyle);
            ry += fontSize / 2 + 2;
            GUI.Label(new Rect(rx, ry, 300, fontSize),
                $"Streak {scoreKeeper.Streak}  Best {scoreKeeper.BestStreak}", _smallStyle);
        }

        if (phaseController.Current == GamePhaseController.Phase.Idle)
        {
            string prompt = $"Press {phaseController.startRoundKey} to start a round";
            if (scoreKeeper != null) prompt += $"   |   Press {scoreKeeper.resetKey} to reset score";
            GUI.Label(new Rect(x, Screen.height - fontSize * 2, 1000, fontSize),
                prompt, _smallStyle);
        }
    }
}
