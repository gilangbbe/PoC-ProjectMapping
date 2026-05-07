using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Spawns and manages a set of static circular obstacles for the Memory
/// Drop "play" phase. Obstacles are pooled so repeated rounds do not churn
/// GC. Each obstacle is a kinematic Rigidbody2D + CircleCollider2D so it
/// blocks the ball but does not fall under gravity.
///
/// Coordinates: input positions are normalized [0..1] with the top-left
/// origin / Y-down convention; converted to world units via
/// <see cref="worldSize"/> + Y-flip, identical to <see cref="BallController"/>.
/// </summary>
public class ObstacleSpawner : MonoBehaviour
{
    public Vector2 worldSize = new Vector2(16f, 9f);
    [Tooltip("Radius in normalized playfield units (0..1).")]
    public float radiusNormalized = 0.04f;
    public Sprite obstacleSprite;
    public Color obstacleColor = new Color(0.95f, 0.55f, 0.10f, 0.9f);

    private readonly List<GameObject> _live = new List<GameObject>();
    private readonly Stack<GameObject> _pool = new Stack<GameObject>();

    public void Spawn(IList<Vector2> normalizedPositions)
    {
        Clear();
        if (normalizedPositions == null) return;
        for (int i = 0; i < normalizedPositions.Count; i++)
        {
            var n = normalizedPositions[i];
            var go = _pool.Count > 0 ? _pool.Pop() : CreateObstacle();
            go.transform.SetParent(transform, false);
            var world = new Vector3(n.x * worldSize.x, (1f - n.y) * worldSize.y, 0f);
            go.transform.position = world;
            float r = radiusNormalized * Mathf.Min(worldSize.x, worldSize.y);
            go.transform.localScale = new Vector3(r * 2f, r * 2f, 1f);
            var col = go.GetComponent<CircleCollider2D>();
            col.radius = 0.5f; // sprite is unit; scale handles size
            go.SetActive(true);
            _live.Add(go);
        }
    }

    public void Clear()
    {
        for (int i = 0; i < _live.Count; i++)
        {
            var go = _live[i];
            go.SetActive(false);
            _pool.Push(go);
        }
        _live.Clear();
    }

    private GameObject CreateObstacle()
    {
        var go = new GameObject("Obstacle");
        var rb = go.AddComponent<Rigidbody2D>();
        rb.bodyType = RigidbodyType2D.Static;
        var col = go.AddComponent<CircleCollider2D>();
        col.radius = 0.5f;
        var sr = go.AddComponent<SpriteRenderer>();
        sr.sprite = obstacleSprite;
        sr.color = obstacleColor;
        return go;
    }
}
