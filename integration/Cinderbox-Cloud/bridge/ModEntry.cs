using System.Reflection;
using System.Runtime.Versioning;
using Cinderbox.CloudBridge.Core;
using StardewModdingAPI;

namespace Cinderbox.CloudBridge;

[SupportedOSPlatform("android21.0")]
public sealed class ModEntry : Mod
{
    private const string GateEvidence = "/sdcard/StardewValley/CloudBridge/path-gate.json";
    private readonly SaveCoordinator coordinator = new(new SnapshotPublisher());
    private AndroidWake? android;

    public override void Entry(IModHelper helper)
    {
        try { android = AndroidWake.TryCreate(); }
        catch (Exception ex)
        {
            Monitor.Log("CloudBridge could not determine the Android application package: " + ex.GetType().Name, LogLevel.Error);
            if (OperatingSystem.IsAndroid()) Environment.FailFast(BridgeContract.FatalPathMessage);
            return;
        }
        if (android is null)
        {
            if (OperatingSystem.IsAndroid()) Environment.FailFast(BridgeContract.FatalPathMessage);
            return;
        }
        if (!BridgeContract.IsEnabled(android.PackageName)) return;
        RequireLayout("Entry");
        helper.Events.GameLoop.SaveCreating += (_, _) => BeginSave("SaveCreating");
        helper.Events.GameLoop.Saving += (_, _) => BeginSave("Saving");
        helper.Events.GameLoop.SaveCreated += (_, _) => CompleteSave("SaveCreated");
        helper.Events.GameLoop.Saved += (_, _) => CompleteSave("Saved");
        Monitor.Log("CloudBridge 0.1.0 enabled; actual game and SMAPI paths both use SavesCloud.", LogLevel.Info);
    }

    private SaveLayout RequireLayout(string stage)
    {
        string? gamePath = null, smapiPath = null;
        try
        {
            Type? program = AppDomain.CurrentDomain.GetAssemblies()
                .Select(assembly => assembly.GetType("StardewValley.Program", false)).FirstOrDefault(type => type is not null);
            MethodInfo? getter = program?.GetMethod("GetSavesFolder", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static,
                binder: null, types: Type.EmptyTypes, modifiers: null);
            gamePath = getter?.Invoke(null, null) as string;
        }
        catch (Exception ex) { Monitor.Log("Cannot verify Program.GetSavesFolder: " + ex.GetType().Name, LogLevel.Error); }
        try { smapiPath = Constants.SavesPath; }
        catch (Exception ex) { Monitor.Log("Cannot verify Constants.SavesPath: " + ex.GetType().Name, LogLevel.Error); }
        PathGateResult gate = PathGate.Evaluate(gamePath, smapiPath);
        if (!gate.Allowed) Monitor.Log(BridgeContract.FatalPathMessage, LogLevel.Error);
        PathGate.Enforce(gate, GateEvidence, stage, Environment.FailFast);
        return gate.Layout!;
    }

    private void BeginSave(string stage)
    {
        SaveLayout layout = RequireLayout(stage);
        coordinator.Begin(layout, ContextReader.Read(layout.ContextPath));
    }

    private void CompleteSave(string stage)
    {
        SaveLayout layout = RequireLayout(stage);
        try
        {
            string farm = Constants.SaveFolderName ?? "";
            PublishedSnapshot? snapshot = coordinator.Complete(layout, farm, ready =>
            {
                try { android!.Notify(ready); }
                catch (Exception ex)
                {
                    // A durable ready record remains available for the host's next scan.
                    Monitor.Log("Snapshot is ready; host wake failed: " + ex.GetType().Name, LogLevel.Warn);
                }
            });
            if (snapshot is not null) Monitor.Log("Cloud snapshot published: " + snapshot.Record.Snapshot, LogLevel.Trace);
        }
        catch (Exception ex)
        {
            Monitor.Log("Cloud snapshot was not published: " + ex.GetType().Name + ": " + ex.Message, LogLevel.Warn);
        }
    }
}
