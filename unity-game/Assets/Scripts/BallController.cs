using UnityEngine;

/// <summary>
/// The Memory Drop ball. Lives at a normalized playfield position; converted
/// into world units via <see cref="worldSize"/> + Y-flip so the same
/// (top-left, Y-down) convention used by the vision pipeline maps cleanly to
/// Unity 2D world coordinates (bottom-left, Y-up).
///
/// Physics is disabled until <see cref="SpawnForDrop"/> is called by the
/// <see cref="GamePhaseController"/> — this lets the player see the ball
/// during Memorize without it falling through projected platforms.
/// </summary>
[RequireComponent(typeof(Rigidbody2D))]
[RequireComponent(typeof(CircleCollider2D))]
public class BallController : MonoBehaviour
{
    public Vector2 worldSize = new Vector2(16f, 9f);
    [Tooltip("Radius in normalized playfield units (0..1).")]
    public float radiusNormalized = 0.025f;
    public SpriteRenderer spriteRenderer;
    [Tooltip("Optional. If assigned, the trail is enabled during Drop and cleared on respawn.")]
    public TrailRenderer trail;

    private Rigidbody2D _rb;
    private CircleCollider2D _collider;
    private Vector2 _spawnNormalized;

    private void Awake()
    {
        _rb = GetComponent<Rigidbody2D>();
        _collider = GetComponent<CircleCollider2D>();
        _rb.bodyType = RigidbodyType2D.Kinematic;
        _collider.radius = radiusNormalized * Mathf.Min(worldSize.x, worldSize.y);
        Hide();
    }

    public void PlaceAtNormalized(Vector2 normalizedTopLeftYDown, bool physicsActive, bool visible)
    {
        _spawnNormalized = normalizedTopLeftYDown;
        var world = NormalizedToWorld(normalizedTopLeftYDown);
        transform.position = new Vector3(world.x, world.y, 0f);
        _rb.velocity = Vector2.zero;
        _rb.angularVelocity = 0f;
        _rb.bodyType = physicsActive ? RigidbodyType2D.Dynamic : RigidbodyType2D.Kinematic;
        if (trail != null)
        {
            trail.Clear();
            trail.emitting = false;
        }
        SetVisible(visible);
    }

    public void SpawnForDrop()
    {
        var world = NormalizedToWorld(_spawnNormalized);
        transform.position = new Vector3(world.x, world.y, 0f);
        _rb.velocity = Vector2.zero;
        _rb.angularVelocity = 0f;
        _rb.bodyType = RigidbodyType2D.Dynamic;
        if (trail != null)
        {
            trail.Clear();
            trail.emitting = true;
        }
        SetVisible(true);
    }

    /// <summary>
    /// Repositions the ball at its memorized spawn point and lets it fall
    /// again. Used by the continuous-drop "play" phase, called either on a
    /// fixed interval or whenever the ball falls off the playfield.
    /// </summary>
    public void RespawnAtMemorizedPosition()
    {
        SpawnForDrop();
    }

    /// <summary>
    /// True once the ball has fallen below the playfield bottom edge by at
    /// least one ball radius. Cheap to call every frame.
    /// </summary>
    public bool IsBelowPlayfield()
    {
        float r = radiusNormalized * Mathf.Min(worldSize.x, worldSize.y);
        return transform.position.y < -r;
    }

    public bool IsOutOfPlayfield()
    {
        float r = radiusNormalized * Mathf.Min(worldSize.x, worldSize.y);
        if (transform.position.y < -r) return true;
        if (transform.position.x < -r) return true;
        if (transform.position.x > worldSize.x + r) return true;
        return false;
    }

    public void Hide()
    {
        SetVisible(false);
        _rb.bodyType = RigidbodyType2D.Kinematic;
        _rb.velocity = Vector2.zero;
        if (trail != null)
        {
            trail.emitting = false;
            trail.Clear();
        }
    }

    private void SetVisible(bool visible)
    {
        if (spriteRenderer != null) spriteRenderer.enabled = visible;
    }

    private Vector2 NormalizedToWorld(Vector2 n)
    {
        return new Vector2(n.x * worldSize.x, (1f - n.y) * worldSize.y);
    }
}
