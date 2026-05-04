using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Mirrors the JSON wire format from <c>vision_service.schemas</c>.
/// JsonUtility requires plain serializable classes; nested arrays of arrays
/// (e.g. polygon points) are handled via the <see cref="Vec2Wire"/> helper.
/// </summary>
[Serializable]
public class GameMapUpdate
{
    public int schema_version;
    public string map_id;
    public int frame_id;
    public long timestamp_ms;
    public SourceInfo source;
    public LatencyInfo latency;
    public DetectedObject[] objects;
    public string[] removed_object_ids;
}

[Serializable]
public class SourceInfo
{
    public int camera_width;
    public int camera_height;
    public int projector_width;
    public int projector_height;
}

[Serializable]
public class LatencyInfo
{
    public float capture_to_receive_ms;
    public float inference_ms;
    public float postprocess_ms;
    public float total_estimated_ms;
}

[Serializable]
public class DetectedObject
{
    public string object_id;
    public int class_id;
    public string class_label;
    public string game_type;
    public float confidence;
    public string state;
    public string collider;
    public int[] bbox_camera_px;
    public float[] centroid_normalized;
    public float[][] polygon_normalized;     // NOTE: JsonUtility cannot deserialize this; consider using a custom parser if needed.
    public float[] velocity_normalized_per_s;
    public int age_frames;
}

/// <summary>
/// Maintains the latest map snapshot indexed by <c>object_id</c>.
/// </summary>
public class GameMapState : MonoBehaviour
{
    public GameMapUpdate Latest { get; private set; }
    public Dictionary<string, DetectedObject> ObjectsById { get; } = new Dictionary<string, DetectedObject>();

    public event Action<GameMapUpdate> OnMapUpdated;

    public void Apply(GameMapUpdate update)
    {
        Latest = update;
        ObjectsById.Clear();
        if (update.objects != null)
        {
            foreach (var o in update.objects)
            {
                ObjectsById[o.object_id] = o;
            }
        }
        OnMapUpdated?.Invoke(update);
    }
}
