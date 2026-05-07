using UnityEngine;

/// <summary>
/// Forces frame-rate-related settings at runtime so a built player matches
/// the editor's responsiveness.
///
/// In editor play mode Unity ignores <see cref="QualitySettings.vSyncCount"/>
/// and uses the editor's own refresh policy, which is why builds often feel
/// slower than the IDE. Setting vSync=0 + a high <see cref="targetFrameRate"/>
/// in a built player closes that gap.
///
/// Attach once in the scene; idempotent.
/// </summary>
[DefaultExecutionOrder(-1000)]
public class RuntimePerf : MonoBehaviour
{
    [Tooltip("0 = vsync off, 1 = every refresh, 2 = every other refresh.")]
    public int vSyncCount = 0;
    [Tooltip("Target FPS when vSyncCount == 0. -1 = uncapped.")]
    public int targetFrameRate = 120;
    [Tooltip("Sleep policy when the main thread is idle. NeverSleep avoids macOS App Nap throttling builds to ~30 fps.")]
    public bool neverSleep = true;
    [Tooltip("Physics step in seconds. 0.02 (50 Hz) is Unity's default; 0.01666 = 60 Hz, smoother but ~20% more CPU.")]
    public float fixedDeltaTime = 0.02f;

    private void Awake()
    {
        QualitySettings.vSyncCount = vSyncCount;
        Application.targetFrameRate = targetFrameRate;
        if (neverSleep) Screen.sleepTimeout = SleepTimeout.NeverSleep;
        if (fixedDeltaTime > 0f) Time.fixedDeltaTime = fixedDeltaTime;
    }
}
