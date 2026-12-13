using Azure.Identity;
using Azure.Messaging.ServiceBus;
using Microsoft.Data.SqlClient;
using System.Text.Json;

// Loyalty API: order-placed events (Service Bus queue `loyalty-events`) earn 1 point per whole currency unit.
// SQL Server on the VM uses SQL auth (Entra auth would need tenant-wide Graph permissions); the password is read from Key Vault\n// by the web VM bootstrap into a locked-down appsettings file, never committed.
var builder = WebApplication.CreateBuilder(args);
var cfg = builder.Configuration;
var sqlHost = cfg["Loyalty:SqlHost"] ?? throw new InvalidOperationException("Loyalty:SqlHost is required");
var connString = new SqlConnectionStringBuilder
{
    DataSource = sqlHost,
    InitialCatalog = "LoyaltyDb",
    UserID = cfg["Loyalty:SqlUser"] ?? "loyalty_app",
    Password = cfg["Loyalty:SqlPassword"] ?? throw new InvalidOperationException("Loyalty:SqlPassword is required"),
    Encrypt = SqlConnectionEncryptOption.Mandatory,
    TrustServerCertificate = true, // self-signed VM certificate until the internal CA issues one
}.ConnectionString;

builder.Services.AddSingleton(new ConnInfo(connString));
var busNamespace = cfg["Loyalty:ServiceBusNamespace"];
if (!string.IsNullOrEmpty(busNamespace))
    builder.Services.AddHostedService(sp => new OrderEventsWorker(busNamespace, connString, cfg["Loyalty:ManagedIdentityClientId"], sp.GetRequiredService<ILogger<OrderEventsWorker>>()));

var app = builder.Build();
app.UseDefaultFiles();
app.UseStaticFiles();

app.MapGet("/healthz", async (ConnInfo ci) =>
{
    await using var c = new SqlConnection(ci.Value);
    await c.OpenAsync();
    return Results.Ok(new { status = "ok" });
});

app.MapGet("/api/loyalty/{customerId}", async (string customerId, ConnInfo ci) =>
{
    await using var c = new SqlConnection(ci.Value);
    await c.OpenAsync();
    await using var cmd = new SqlCommand("SELECT ISNULL(SUM(Points),0) FROM dbo.PointsLedger WHERE CustomerId=@c", c);
    cmd.Parameters.AddWithValue("@c", customerId);
    return Results.Ok(new { customerId, points = (int)(await cmd.ExecuteScalarAsync())! });
});

app.MapPost("/api/events/orders", async (OrderEvent e, ConnInfo ci) =>
{
    // Direct integration for the orders service (VNet-only); same idempotent path as the queue worker.
    if (string.IsNullOrWhiteSpace(e.CustomerId) || string.IsNullOrWhiteSpace(e.OrderId) || e.Total < 0)
        return Results.BadRequest(new { error = "customerId, orderId and a non-negative total are required" });
    var added = await Ledger.ApplyOrderAsync(ci.Value, e, CancellationToken.None);
    return Results.Ok(new { customerId = e.CustomerId, orderId = e.OrderId, applied = added });
});

app.Run();

public record ConnInfo(string Value);
public record OrderEvent(string CustomerId, string OrderId, decimal Total);

public static class Ledger
{
    public static async Task<bool> ApplyOrderAsync(string connString, OrderEvent e, CancellationToken ct)
    {
        await using var c = new SqlConnection(connString);
        await c.OpenAsync(ct);
        // The unique (CustomerId, OrderId) index makes redelivery and post-failover replay idempotent.
        await using var cmd = new SqlCommand(
            @"IF NOT EXISTS (SELECT 1 FROM dbo.PointsLedger WHERE CustomerId=@c AND OrderId=@o)
              BEGIN INSERT dbo.PointsLedger(CustomerId, OrderId, Points, Reason) VALUES(@c,@o,@p,'order'); SELECT 1; END
              ELSE SELECT 0", c);
        cmd.Parameters.AddWithValue("@c", e.CustomerId);
        cmd.Parameters.AddWithValue("@o", e.OrderId);
        cmd.Parameters.AddWithValue("@p", (int)Math.Floor(e.Total));
        try { return (int)(await cmd.ExecuteScalarAsync(ct))! == 1; }
        catch (SqlException ex) when (ex.Number is 2601 or 2627) { return false; }
    }
}

public class OrderEventsWorker(string ns, string connString, string? clientId, ILogger<OrderEventsWorker> log) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        var cred = new ManagedIdentityCredential(clientId);
        await using var client = new ServiceBusClient($"{ns}.servicebus.windows.net", cred);
        await using var receiver = client.CreateReceiver("loyalty-events");
        while (!ct.IsCancellationRequested)
        {
            try
            {
                var msg = await receiver.ReceiveMessageAsync(TimeSpan.FromSeconds(10), ct);
                if (msg is null) continue;
                OrderEvent? e = null;
                try { e = JsonSerializer.Deserialize<OrderEvent>(msg.Body.ToArray(), new JsonSerializerOptions(JsonSerializerDefaults.Web)); }
                catch (JsonException) { }
                if (e is null || string.IsNullOrWhiteSpace(e.CustomerId) || string.IsNullOrWhiteSpace(e.OrderId))
                {
                    await receiver.DeadLetterMessageAsync(msg, "invalid-event", cancellationToken: ct);
                    continue;
                }
                await Ledger.ApplyOrderAsync(connString, e, ct);
                await receiver.CompleteMessageAsync(msg, ct);
            }
            catch (OperationCanceledException) { break; }
            catch (Exception ex)
            {
                log.LogError(ex, "loyalty-events processing failed; retrying");
                await Task.Delay(TimeSpan.FromSeconds(5), ct);
            }
        }
    }
}
