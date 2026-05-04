using System;
using System.Collections.Concurrent;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;

/// <summary>
/// Connects to the vision-service WebSocket at <c>ws://127.0.0.1:8765/maps</c>,
/// parses incoming JSON game-map updates on a background task and enqueues
/// them for the main thread to drain in <see cref="Update"/>.
/// </summary>
public class VisionMapClient : MonoBehaviour
{
    [Tooltip("ws://host:port/maps")]
    public string serverUrl = "ws://127.0.0.1:8765/maps";

    public GameMapState state;

    private ClientWebSocket _socket;
    private CancellationTokenSource _cts;
    private readonly ConcurrentQueue<GameMapUpdate> _queue = new ConcurrentQueue<GameMapUpdate>();

    private async void Start()
    {
        if (state == null)
        {
            Debug.LogError("VisionMapClient: GameMapState reference not set");
            enabled = false;
            return;
        }
        _cts = new CancellationTokenSource();
        await ConnectAsync(_cts.Token);
    }

    private async Task ConnectAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                _socket = new ClientWebSocket();
                await _socket.ConnectAsync(new Uri(serverUrl), ct);
                Debug.Log($"VisionMapClient: connected to {serverUrl}");
                _ = Task.Run(() => ReceiveLoop(ct), ct);
                return;
            }
            catch (Exception ex)
            {
                Debug.LogWarning($"VisionMapClient: connect failed ({ex.Message}); retry in 2s");
                try { _socket?.Dispose(); } catch { }
                await Task.Delay(2000, ct);
            }
        }
    }

    private async Task ReceiveLoop(CancellationToken ct)
    {
        var buffer = new byte[64 * 1024];
        var sb = new StringBuilder();
        while (!ct.IsCancellationRequested && _socket.State == WebSocketState.Open)
        {
            sb.Clear();
            WebSocketReceiveResult result;
            do
            {
                result = await _socket.ReceiveAsync(new ArraySegment<byte>(buffer), ct);
                sb.Append(Encoding.UTF8.GetString(buffer, 0, result.Count));
            } while (!result.EndOfMessage);

            if (result.MessageType == WebSocketMessageType.Close) break;

            try
            {
                var update = JsonUtility.FromJson<GameMapUpdate>(sb.ToString());
                if (update != null) _queue.Enqueue(update);
            }
            catch (Exception ex)
            {
                Debug.LogWarning($"VisionMapClient: parse failed: {ex.Message}");
            }
        }
    }

    private void Update()
    {
        // Drain only the most recent update — older ones are stale.
        GameMapUpdate latest = null;
        while (_queue.TryDequeue(out var upd)) latest = upd;
        if (latest != null) state.Apply(latest);
    }

    private void OnDestroy()
    {
        _cts?.Cancel();
        try { _socket?.Dispose(); } catch { }
    }
}
