using System;
using UnityEngine;

/// <summary>
/// Tracks Memory Drop scoring across rounds:
/// <list type="bullet">
///   <item><see cref="Round"/>: how many rounds have been played (1-based once the first round starts).</item>
///   <item><see cref="Wins"/> / <see cref="Misses"/>: cumulative outcome counts.</item>
///   <item><see cref="Streak"/>: current consecutive-win streak.</item>
///   <item><see cref="BestStreak"/>: highest streak this session.</item>
/// </list>
///
/// Persisted only in memory (resets when the scene reloads or the operator
/// presses <see cref="resetKey"/>). Phase 3 deliberately keeps scoring
/// session-local — high-score persistence is out of scope for the prototype.
/// </summary>
public class ScoreKeeper : MonoBehaviour
{
    public int Round { get; private set; } = 0;
    public int Wins { get; private set; } = 0;
    public int Misses { get; private set; } = 0;
    public int Streak { get; private set; } = 0;
    public int BestStreak { get; private set; } = 0;

    [Tooltip("Press this key during Idle to reset all scores back to zero.")]
    public KeyCode resetKey = KeyCode.R;

    public event Action OnScoreChanged;

    /// <summary>Called by <see cref="GamePhaseController"/> at the start of every Memorize phase.</summary>
    public void BeginRound()
    {
        Round += 1;
        OnScoreChanged?.Invoke();
    }

    /// <summary>Called when the round resolves with a hit.</summary>
    public void RecordWin()
    {
        Wins += 1;
        Streak += 1;
        if (Streak > BestStreak) BestStreak = Streak;
        OnScoreChanged?.Invoke();
    }

    /// <summary>Called when the round resolves without a hit.</summary>
    public void RecordMiss()
    {
        Misses += 1;
        Streak = 0;
        OnScoreChanged?.Invoke();
    }

    private void Update()
    {
        if (Input.GetKeyDown(resetKey))
        {
            Reset();
        }
    }

    public void Reset()
    {
        Round = 0;
        Wins = 0;
        Misses = 0;
        Streak = 0;
        BestStreak = 0;
        OnScoreChanged?.Invoke();
    }
}
