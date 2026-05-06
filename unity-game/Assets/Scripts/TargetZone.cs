using System;
using UnityEngine;

/// <summary>
/// The Memory Drop target spot. A circular trigger collider that fires
/// <see cref="OnBallEntered"/> the first time the ball enters it during a
/// round. Visibility is controlled by <see cref="GamePhaseController"/>:
/// shown during Memorize, hidden during Build/Drop, revealed again in Result.
/// </summary>
[RequireComponent(typeof(CircleCollider2D))]
public class TargetZone : MonoBehaviour
{
    public Vector2 worldSize = new Vector2(16f, 9f);
    [Tooltip("Radius in normalized playfield units (0..1).")]
    public float radiusNormalized = 0.05f;
    public SpriteRenderer spriteRenderer;

    [Header("Pulse animation (shown while visible)")]
    [Tooltip("How much the sprite scale oscillates around 1.0. 0 disables the pulse.")]
    public float pulseAmplitude = 0.15f;
    [Tooltip("Pulse cycles per second.")]
    public float pulseFrequencyHz = 1.5f;

    public event Action OnBallEntered;

    private CircleCollider2D _collider;
    private bool _ballEnteredThisRound;
    private Vector3 _baseScale = Vector3.one;

    private void Awake()
    {
        _collider = GetComponent<CircleCollider2D>();
        _collider.isTrigger = true;
        _collider.radius = radiusNormalized * Mathf.Min(worldSize.x, worldSize.y);
        if (spriteRenderer != null) _baseScale = spriteRenderer.transform.localScale;
        Hide();
    }

    private void Update()
    {
        if (spriteRenderer == null || !spriteRenderer.enabled || pulseAmplitude <= 0f) return;
        float pulse = 1f + pulseAmplitude * Mathf.Sin(Time.time * pulseFrequencyHz * Mathf.PI * 2f);
        spriteRenderer.transform.localScale = _baseScale * pulse;
    }

    public void PlaceAtNormalized(Vector2 normalizedTopLeftYDown, bool visible)
    {
        var world = new Vector2(normalizedTopLeftYDown.x * worldSize.x,
                                (1f - normalizedTopLeftYDown.y) * worldSize.y);
        transform.position = new Vector3(world.x, world.y, 0f);
        _ballEnteredThisRound = false;
        SetVisible(visible);
    }

    public void Reveal() => SetVisible(true);
    public void Hide() => SetVisible(false);

    private void SetVisible(bool visible)
    {
        if (spriteRenderer != null) spriteRenderer.enabled = visible;
    }

    private void OnTriggerEnter2D(Collider2D other)
    {
        if (_ballEnteredThisRound) return;
        if (other.GetComponent<BallController>() == null) return;
        _ballEnteredThisRound = true;
        OnBallEntered?.Invoke();
    }
}
