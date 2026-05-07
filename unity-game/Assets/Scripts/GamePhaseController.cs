using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// Drives the Memory Drop game state machine:
/// <c>Idle → Memorize → Build → Play → Result → Idle</c>.
///
/// Behaviour (Phase 4 redesign):
/// <list type="bullet">
/// <item><b>Memorize</b>: ball + target visible, physics off.</item>
/// <item><b>Build</b>: ball + target hidden; player builds a physical
///   structure on the table; live colliders update from the vision
///   service.</item>
/// <item><b>Play</b>: ball is dropped on a fixed interval and the player
///   keeps interacting with their physical objects (live colliders stay
///   updating). Random obstacles are spawned to add difficulty. The round
///   only ends when the ball touches the target — there is no per-drop
///   timeout, only a generous safety cap (<see cref="playMaxSeconds"/>).</item>
/// <item><b>Result</b>: brief flash + score update, then back to Idle.</item>
/// </list>
/// </summary>
public class GamePhaseController : MonoBehaviour
{
    public enum Phase { Idle, Memorize, Build, Play, Result }

    [Header("Round timings (seconds)")]
    public float memorizeSeconds = 3f;
    public float buildSeconds = 15f;
    [Tooltip("How often a fresh ball is dropped during Play.")]
    public float dropIntervalSeconds = 2.5f;
    [Tooltip("Hard safety cap on a single Play phase. Records a MISS if reached.")]
    public float playMaxSeconds = 60f;
    public float resultSeconds = 3f;

    [Header("Obstacles")]
    [Tooltip("Number of random obstacles spawned at the start of Play.")]
    public int obstacleCount = 3;

    [Header("Wiring")]
    public PlayfieldRandomizer randomizer;
    public BallController ball;
    public TargetZone target;
    public DynamicColliderManager colliderManager;
    public GameMapState mapState;
    [Tooltip("Optional. Spawns physical obstacles during Play.")]
    public ObstacleSpawner obstacleSpawner;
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
    private float _nextDropAt;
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
                if (Time.time >= _phaseEndsAt) BeginPlay();
                break;
            case Phase.Play:
                TickPlay();
                break;
            case Phase.Result:
                if (Time.time >= _phaseEndsAt) SetPhase(Phase.Idle);
                break;
        }
    }

    private void TickPlay()
    {
        // End-of-round condition: target hit (win) OR safety timeout (miss).
        if (_ballEnteredTarget)
        {
            BeginResult();
            return;
        }
        if (Time.time >= _phaseEndsAt)
        {
            BeginResult();
            return;
        }
        // Continuous drop: respawn on the configured interval, OR sooner if
        // the ball has already left the playfield (e.g. rolled off the
        // table) so the player isn't waiting for nothing.
        if (Time.time >= _nextDropAt || (ball != null && ball.IsOutOfPlayfield()))
        {
            if (ball != null) ball.RespawnAtMemorizedPosition();
            _nextDropAt = Time.time + dropIntervalSeconds;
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
        if (obstacleSpawner != null) obstacleSpawner.Clear();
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

    private void BeginPlay()
    {
        // Phase 4: live colliders STAY updating during Play so the player
        // can keep moving real objects to nudge the ball into the target.
        if (colliderManager != null) colliderManager.freezeUpdates = false;
        // Reveal the target so the player has something to aim at.
        if (target != null) target.Reveal();
        // Spawn random obstacles in the middle band for difficulty.
        if (obstacleSpawner != null && randomizer != null && obstacleCount > 0)
        {
            // We need the last-picked positions; conservatively re-pick from
            // current ball / target world positions translated back to
            // normalized space.
            Vector2 ballNorm = WorldToNormalized(ball != null ? (Vector2)ball.transform.position : Vector2.zero);
            Vector2 targetNorm = WorldToNormalized(target != null ? (Vector2)target.transform.position : Vector2.zero);
            var obstacles = randomizer.PickObstacles(
                obstacleCount, ballNorm, targetNorm, randomizer.minDistanceNormalized * 0.4f);
            obstacleSpawner.Spawn(obstacles);
        }
        if (ball != null) ball.SpawnForDrop();
        _nextDropAt = Time.time + dropIntervalSeconds;
        SetPhase(Phase.Play, playMaxSeconds);
    }

    private void BeginResult()
    {
        if (target != null) target.Reveal();
        if (obstacleSpawner != null) obstacleSpawner.Clear();
        if (ball != null) ball.Hide();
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
        if (Current == Phase.Play) _ballEnteredTarget = true;
    }

    private Vector2 WorldToNormalized(Vector2 world)
    {
        Vector2 ws = ball != null ? ball.worldSize : new Vector2(16f, 9f);
        if (ws.x <= 0f || ws.y <= 0f) return Vector2.zero;
        return new Vector2(world.x / ws.x, 1f - world.y / ws.y);
    }
}

