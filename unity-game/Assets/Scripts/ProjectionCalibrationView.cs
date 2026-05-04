using UnityEngine;

/// <summary>
/// Renders a calibration grid + 4 corner markers in projector pixel space so
/// the operator can compare the projected output against the camera feed when
/// running <c>tools/calibrate_projector.py</c>.
/// </summary>
[RequireComponent(typeof(LineRenderer))]
public class ProjectionCalibrationView : MonoBehaviour
{
    public Vector2 worldSize = new Vector2(16f, 9f);
    public int gridDivisions = 8;
    public Color gridColor = new Color(1f, 1f, 1f, 0.4f);
    public float markerSize = 0.5f;

    private void Start()
    {
        DrawGrid();
        DrawCornerMarkers();
    }

    private void DrawGrid()
    {
        var parent = new GameObject("CalibrationGrid").transform;
        parent.SetParent(transform, false);
        for (int i = 0; i <= gridDivisions; i++)
        {
            float t = (float)i / gridDivisions;
            CreateLine(parent, $"vline_{i}",
                new Vector3(t * worldSize.x, 0, 0),
                new Vector3(t * worldSize.x, worldSize.y, 0));
            CreateLine(parent, $"hline_{i}",
                new Vector3(0, t * worldSize.y, 0),
                new Vector3(worldSize.x, t * worldSize.y, 0));
        }
    }

    private void DrawCornerMarkers()
    {
        Vector2[] corners =
        {
            new Vector2(0, 0),
            new Vector2(worldSize.x, 0),
            new Vector2(worldSize.x, worldSize.y),
            new Vector2(0, worldSize.y),
        };
        foreach (var c in corners)
        {
            var go = GameObject.CreatePrimitive(PrimitiveType.Quad);
            go.name = $"Marker_{c.x:F0}_{c.y:F0}";
            go.transform.SetParent(transform, false);
            go.transform.position = new Vector3(c.x, c.y, 0f);
            go.transform.localScale = new Vector3(markerSize, markerSize, 1f);
        }
    }

    private void CreateLine(Transform parent, string name, Vector3 a, Vector3 b)
    {
        var go = new GameObject(name);
        go.transform.SetParent(parent, false);
        var lr = go.AddComponent<LineRenderer>();
        lr.positionCount = 2;
        lr.useWorldSpace = false;
        lr.widthMultiplier = 0.02f;
        lr.startColor = lr.endColor = gridColor;
        lr.SetPosition(0, a);
        lr.SetPosition(1, b);
    }
}
