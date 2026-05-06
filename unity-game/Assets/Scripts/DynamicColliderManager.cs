using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Spawns and updates one PolygonCollider2D per active detected object.
/// Pools GameObjects on removal to avoid GC churn.
/// Coordinates: input polygons are normalized [0..1] with top-left origin and
/// Y down. We map them into world units via <see cref="worldSize"/> and flip Y.
/// </summary>
public class DynamicColliderManager : MonoBehaviour
{
    public GameMapState state;
    public Vector2 worldSize = new Vector2(16f, 9f);
    public Material lineMaterial;

    /// <summary>
    /// When true, incoming map updates are ignored and the existing
    /// colliders are left untouched. Used by <see cref="GamePhaseController"/>
    /// during the Drop phase so the ball sees a stable level snapshot.
    /// </summary>
    [HideInInspector]
    public bool freezeUpdates = false;

    private readonly Dictionary<string, GameObject> _live = new Dictionary<string, GameObject>();
    private readonly Stack<GameObject> _pool = new Stack<GameObject>();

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
        if (freezeUpdates) return;

        var seen = new HashSet<string>();
        if (update.objects != null)
        {
            foreach (var obj in update.objects)
            {
                if (obj.polygon_normalized_flat == null || obj.polygon_normalized_flat.Length < 6) continue;
                seen.Add(obj.object_id);
                var go = GetOrCreate(obj.object_id);
                ApplyPolygon(go, obj);
            }
        }

        // Remove objects no longer present (or explicitly removed).
        var stale = new List<string>();
        foreach (var kv in _live)
        {
            if (!seen.Contains(kv.Key)) stale.Add(kv.Key);
        }
        foreach (var id in stale) Recycle(id);
    }

    private GameObject GetOrCreate(string id)
    {
        if (_live.TryGetValue(id, out var existing)) return existing;
        GameObject go = _pool.Count > 0 ? _pool.Pop() : new GameObject("DynObj");
        go.transform.SetParent(transform, false);
        go.SetActive(true);
        if (go.GetComponent<PolygonCollider2D>() == null) go.AddComponent<PolygonCollider2D>();
        if (go.GetComponent<LineRenderer>() == null)
        {
            var lr = go.AddComponent<LineRenderer>();
            lr.material = lineMaterial;
            lr.widthMultiplier = 0.05f;
            lr.useWorldSpace = false;
            lr.loop = true;
        }
        _live[id] = go;
        return go;
    }

    private void Recycle(string id)
    {
        if (!_live.TryGetValue(id, out var go)) return;
        go.SetActive(false);
        _live.Remove(id);
        _pool.Push(go);
    }

    private void ApplyPolygon(GameObject go, DetectedObject obj)
    {
        go.name = $"{obj.class_label}:{obj.object_id}";
        int n = obj.polygon_normalized_flat.Length / 2;
        var pts = new Vector2[n];
        for (int i = 0; i < n; i++)
        {
            float nx = obj.polygon_normalized_flat[i * 2];
            float ny = obj.polygon_normalized_flat[i * 2 + 1];
            pts[i] = new Vector2(nx * worldSize.x, (1f - ny) * worldSize.y);
        }
        var col = go.GetComponent<PolygonCollider2D>();
        col.points = pts;

        var lr = go.GetComponent<LineRenderer>();
        lr.positionCount = n;
        for (int i = 0; i < n; i++)
        {
            lr.SetPosition(i, new Vector3(pts[i].x, pts[i].y, 0f));
        }
    }
}
