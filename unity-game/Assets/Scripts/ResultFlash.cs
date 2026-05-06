using System.Collections;
using UnityEngine;

/// <summary>
/// Full-screen IMGUI colour flash played when a Memory Drop round resolves.
/// Green for a win, red for a miss; fades out over <see cref="durationSeconds"/>.
/// Pure IMGUI so no extra UI hierarchy is required in the scene.
/// </summary>
public class ResultFlash : MonoBehaviour
{
    public float durationSeconds = 0.6f;
    public Color winColor = new Color(0.20f, 0.90f, 0.30f, 0.55f);
    public Color missColor = new Color(0.95f, 0.25f, 0.25f, 0.55f);

    private float _alpha = 0f;
    private Color _color = Color.clear;
    private Texture2D _tex;

    private void Awake()
    {
        _tex = new Texture2D(1, 1);
        _tex.SetPixel(0, 0, Color.white);
        _tex.Apply();
    }

    public void Play(bool win)
    {
        StopAllCoroutines();
        _color = win ? winColor : missColor;
        StartCoroutine(FadeRoutine());
    }

    private IEnumerator FadeRoutine()
    {
        _alpha = 1f;
        float t = 0f;
        while (t < durationSeconds)
        {
            t += Time.deltaTime;
            _alpha = Mathf.Clamp01(1f - t / durationSeconds);
            yield return null;
        }
        _alpha = 0f;
    }

    private void OnGUI()
    {
        if (_alpha <= 0f) return;
        var prev = GUI.color;
        GUI.color = new Color(_color.r, _color.g, _color.b, _color.a * _alpha);
        GUI.DrawTexture(new Rect(0, 0, Screen.width, Screen.height), _tex);
        GUI.color = prev;
    }
}
