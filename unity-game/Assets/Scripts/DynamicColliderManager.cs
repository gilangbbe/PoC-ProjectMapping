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

    // Reused per-frame buffers to keep `OnMapUpdated` allocation-free; this
    // matters in standalone player builds where IL2CPP's GC is more punishing
    // than the editor's mono GC.
    private readonly HashSet<string> _seenScratch = new HashSet<string>();
    private readonly List<string> _staleScratch = new List<string>();
    private Vector2[] _pointsScratch = new Vector2[64];
    private Vector3[] _linePointsScratch = new Vector3[64];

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

        _seenScratch.Clear();
        if (update.objects != null)
        {
            foreach (var obj in update.objects)
            {
                if (obj.polygon_normalized_flat == null || obj.polygon_normalized_flat.Length < 6) continue;
                _seenScratch.Add(obj.object_id);
                var go = GetOrCreate(obj.object_id);
                ApplyPolygon(go, obj);
            }
        }

        // Remove objects no longer present (or explicitly removed).
        _staleScratch.Clear();
        foreach (var kv in _live)
        {
            if (!_seenScratch.Contains(kv.Key)) _staleScratch.Add(kv.Key);
        }
        for (int i = 0; i < _staleScratch.Count; i++) Recycle(_staleScratch[i]);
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
        if (_pointsScratch.Length < n)
        {
            _pointsScratch = new Vector2[Mathf.NextPowerOfTwo(n)];
            _linePointsScratch = new Vector3[_pointsScratch.Length];
        }
        for (int i = 0; i < n; i++)
        {
            float nx = obj.polygon_normalized_flat[i * 2];
            float ny = obj.polygon_normalized_flat[i * 2 + 1];
            float wx = nx * worldSize.x;
            float wy = (1f - ny) * worldSize.y;
            _pointsScratch[i] = new Vector2(wx, wy);
            _linePointsScratch[i] = new Vector3(wx, wy, 0f);
        }
        var col = go.GetComponent<PolygonCollider2D>();
        // PolygonCollider2D.SetPath needs an array of exactly the path
        // length; we keep a single resizable trim buffer to avoid per-frame
        // allocations in the hot path.
        col.pathCount = 1;
        col.SetPath(0, TrimTo(_pointsScratch, n));

        var lr = go.GetComponent<LineRenderer>();
        lr.positionCount = n;
        lr.SetPositions(TrimTo3(_linePointsScratch, n));
    }

    // Cached trimmed arrays sized to the most recent polygon length so the
    // SetPath / SetPositions calls do not allocate every frame.
    private Vector2[] _trimmedPoints = System.Array.Empty<Vector2>();
    private Vector3[] _trimmedLine = System.Array.Empty<Vector3>();

    private Vector2[] TrimTo(Vector2[] src, int n)
    {
        if (_trimmedPoints.Length != n) _trimmedPoints = new Vector2[n];
        System.Array.Copy(src, _trimmedPoints, n);
        return _trimmedPoints;
    }

    private Vector3[] TrimTo3(Vector3[] src, int n)
    {
        if (_trimmedLine.Length != n) _trimmedLine = new Vector3[n];
        System.Array.Copy(src, _trimmedLine, n);
        return _trimmedLine;
    }
}
