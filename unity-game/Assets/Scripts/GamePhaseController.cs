using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Drives the Memory Drop game state machine:
/// <c>Idle → Memorize → Build → Drop → Result → Idle</c>.
/// Owns the round's ball-spawn and target positions in normalized playfield
/// coordinates, controls when <see cref="DynamicColliderManager"/> is allowed
/// to update its colliders, and triggers ball spawning at the start of Drop.
///
/// All durations are configured at edit-time but can be overridden from the
/// vision service's <c>/config</c> response if a future agent wires that in.
/// </summary>
public class GamePhaseController : MonoBehaviour
{
    public enum Phase { Idle, Memorize, Build, Drop, Result }

    [Header("Round timings (seconds)")]
    public float memorizeSeconds = 3f;
    public float buildSeconds = 15f;
    public float dropTimeoutSeconds = 10f;
    public float resultSeconds = 3f;

    [Header("Wiring")]
    public PlayfieldRandomizer randomizer;
    public BallController ball;
    public TargetZone target;
    public DynamicColliderManager colliderManager;
    public GameMapState mapState;
    [Tooltip("Optional. If assigned, scoring is updated on every round.")]
    public ScoreKeeper scoreKeeper;
    [Tooltip("Optional. If assigned, memorize/build durations and min-distance are scaled per round.")]
    public DifficultyProgression difficulty;
    [Tooltip("Optional. Plays a flash on win or miss.")]
    public ResultFlash resultFlash;

    [Header("Input")]
    public KeyCode startRoundKey = KeyCode.Space;

    public Phase Current { get; private set; } = Phase.Idle;
    public float PhaseSecondsRemaining { get; private set; }
    public string LastResultText { get; private set; } = "";

    public event Action<Phase> OnPhaseChanged;

    private float _phaseEndsAt;
    private bool _ballEnteredTarget;

    private void OnEnable()
    {
        if (target != null) target.OnBallEntered += HandleBallEnteredTarget;
    }

    private void OnDisable()
    {
        if (target != null) target.OnBallEntered -= HandleBallEnteredTarget;
    }

    private void Start()
    {
        SetPhase(Phase.Idle);
    }

    private void Update()
    {
        PhaseSecondsRemaining = Mathf.Max(0f, _phaseEndsAt - Time.time);

        switch (Current)
        {
            case Phase.Idle:
                if (Input.GetKeyDown(startRoundKey)) BeginMemorize();
                break;
            case Phase.Memorize:
                if (Time.time >= _phaseEndsAt) BeginBuild();
                break;
            case Phase.Build:
                if (Time.time >= _phaseEndsAt) BeginDrop();
                break;
            case Phase.Drop:
                if (_ballEnteredTarget || Time.time >= _phaseEndsAt) BeginResult();
                break;
            case Phase.Result:
                if (Time.time >= _phaseEndsAt) SetPhase(Phase.Idle);
                break;
        }
    }

    // -- transitions ------------------------------------------------------
    private void BeginMemorize()
    {
        if (randomizer == null || ball == null || target == null)
        {
            Debug.LogError("GamePhaseController: missing references");
            return;
        }
        if (scoreKeeper != null) scoreKeeper.BeginRound();
        if (difficulty != null && scoreKeeper != null)
        {
            difficulty.ApplyTo(this, randomizer, scoreKeeper.Round);
        }
        var (ballPos, targetPos) = randomizer.PickRound();
        ball.PlaceAtNormalized(ballPos, physicsActive: false, visible: true);
        target.PlaceAtNormalized(targetPos, visible: true);
        if (colliderManager != null) colliderManager.freezeUpdates = false;
        _ballEnteredTarget = false;
        SetPhase(Phase.Memorize, memorizeSeconds);
    }

    private void BeginBuild()
    {
        // Hide ball and target so the player must rely on memory.
        if (ball != null) ball.Hide();
        if (target != null) target.Hide();
        // Live preview of physical platforms is allowed during the build phase.
        if (colliderManager != null) colliderManager.freezeUpdates = false;
        SetPhase(Phase.Build, buildSeconds);
    }

    private void BeginDrop()
    {
        // Snapshot the level: platforms are now frozen until the round ends.
        if (colliderManager != null) colliderManager.freezeUpdates = true;
        if (ball != null) ball.SpawnForDrop();
        SetPhase(Phase.Drop, dropTimeoutSeconds);
    }

    private void BeginResult()
    {
        if (target != null) target.Reveal();
        bool win = _ballEnteredTarget;
        LastResultText = win ? "WIN" : "MISS";
        if (scoreKeeper != null)
        {
            if (win) scoreKeeper.RecordWin();
            else scoreKeeper.RecordMiss();
        }
        if (resultFlash != null) resultFlash.Play(win);
        SetPhase(Phase.Result, resultSeconds);
    }

    private void SetPhase(Phase next, float duration = 0f)
    {
        Current = next;
        _phaseEndsAt = Time.time + duration;
        PhaseSecondsRemaining = duration;
        OnPhaseChanged?.Invoke(next);
    }

    private void HandleBallEnteredTarget()
    {
        if (Current == Phase.Drop) _ballEnteredTarget = true;
    }
}
