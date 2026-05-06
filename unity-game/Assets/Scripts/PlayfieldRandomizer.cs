using UnityEngine;

/// <summary>
/// Picks a random ball-spawn and target position for each Memory Drop round.
/// Both points are returned in normalized playfield coordinates with the
/// top-left, Y-down convention used by the vision pipeline.
///
/// The ball spawn is sampled in the upper band of the playfield (so it has
/// room to fall under gravity), the target in the lower band, and the two
/// must be at least <see cref="minDistanceNormalized"/> apart so the puzzle
/// is non-trivial.
/// </summary>
public class PlayfieldRandomizer : MonoBehaviour
{
    public Vector2 ballSpawnYRange = new Vector2(0.05f, 0.30f);
    public Vector2 targetSpawnYRange = new Vector2(0.65f, 0.92f);
    public Vector2 xRange = new Vector2(0.10f, 0.90f);
    public float minDistanceNormalized = 0.4f;
    [Tooltip("Set to a non-zero value for reproducible rounds.")]
    public int rngSeed = 0;
    public int maxAttempts = 32;

    private System.Random _rng;

    private void Awake()
    {
        _rng = rngSeed != 0 ? new System.Random(rngSeed) : new System.Random();
    }

    public (Vector2 ball, Vector2 target) PickRound()
    {
        Vector2 ball = SamplePoint(ballSpawnYRange);
        Vector2 target = SamplePoint(targetSpawnYRange);
        for (int i = 0; i < maxAttempts; i++)
        {
            if (Vector2.Distance(ball, target) >= minDistanceNormalized) break;
            target = SamplePoint(targetSpawnYRange);
        }
        return (ball, target);
    }

    private Vector2 SamplePoint(Vector2 yRange)
    {
        float x = Lerp(xRange.x, xRange.y, (float)_rng.NextDouble());
        float y = Lerp(yRange.x, yRange.y, (float)_rng.NextDouble());
        return new Vector2(x, y);
    }

    private static float Lerp(float a, float b, float t) => a + (b - a) * t;
}
