using UnityEngine;

/// <summary>
/// Difficulty progression for Memory Drop. Pure function of round number:
/// every round shaves a bit off the memorize time and pushes the ball/target
/// further apart, capped by the configured floors/ceilings so the puzzle
/// never becomes literally impossible.
///
/// Apply by reading the round number from <see cref="ScoreKeeper.Round"/>
/// and calling <see cref="ApplyTo"/> on the phase controller + randomizer
/// at the start of every Memorize phase.
/// </summary>
public class DifficultyProgression : MonoBehaviour
{
    [Header("Memorize-time decay")]
    public float memorizeStartSeconds = 3.0f;
    public float memorizeMinSeconds = 1.0f;
    public float memorizeDecayPerRound = 0.15f;

    [Header("Build-time decay")]
    public float buildStartSeconds = 15.0f;
    public float buildMinSeconds = 8.0f;
    public float buildDecayPerRound = 0.5f;

    [Header("Min ball↔target distance growth")]
    public float minDistanceStart = 0.40f;
    public float minDistanceMax = 0.70f;
    public float minDistanceGrowthPerRound = 0.02f;

    public void ApplyTo(GamePhaseController phase, PlayfieldRandomizer randomizer, int roundNumber)
    {
        // Round 1 -> 0 levels of progression applied; round 2 -> 1; etc.
        int level = Mathf.Max(0, roundNumber - 1);

        if (phase != null)
        {
            phase.memorizeSeconds = Mathf.Max(memorizeMinSeconds,
                memorizeStartSeconds - memorizeDecayPerRound * level);
            phase.buildSeconds = Mathf.Max(buildMinSeconds,
                buildStartSeconds - buildDecayPerRound * level);
        }

        if (randomizer != null)
        {
            randomizer.minDistanceNormalized = Mathf.Min(minDistanceMax,
                minDistanceStart + minDistanceGrowthPerRound * level);
        }
    }
}
