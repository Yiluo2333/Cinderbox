using System.Reflection;
using Cinderbox.CloudBridge.Core;

namespace Cinderbox.CloudBridge;

internal sealed class AndroidWake
{
    private readonly object context;
    private readonly Type intentType;
    private readonly Type componentType;
    public string PackageName { get; }

    private AndroidWake(object context, string packageName)
    {
        this.context = context;
        PackageName = packageName;
        intentType = Type.GetType("Android.Content.Intent, Mono.Android", true)!;
        componentType = Type.GetType("Android.Content.ComponentName, Mono.Android", true)!;
    }

    public static AndroidWake? TryCreate()
    {
        Type? application = Type.GetType("Android.App.Application, Mono.Android", false);
        if (application is null) return null;
        object? context = application.GetProperty("Context", BindingFlags.Public | BindingFlags.Static)?.GetValue(null);
        if (context is null) throw new InvalidOperationException("Android application context is unavailable.");
        string? package = context.GetType().GetProperty("PackageName")?.GetValue(context) as string;
        if (string.IsNullOrEmpty(package)) throw new InvalidOperationException("Android application package is unavailable.");
        return new(context, package);
    }

    public void Notify(PublishedSnapshot snapshot)
    {
        object intent = Activator.CreateInstance(intentType)!;
        object component = Activator.CreateInstance(componentType, BridgeContract.PackageName, BridgeContract.Receiver)!;
        try
        {
            intentType.GetMethod("SetAction", new[] { typeof(string) })!.Invoke(intent, new object[] { BridgeContract.Action });
            intentType.GetMethod("SetComponent", new[] { componentType })!.Invoke(intent, new[] { component });
            MethodInfo put = intentType.GetMethod("PutExtra", new[] { typeof(string), typeof(string) })!;
            put.Invoke(intent, new object[] { "platform", snapshot.Record.Platform });
            put.Invoke(intent, new object[] { "farm", snapshot.Record.Farm });
            put.Invoke(intent, new object[] { "snapshot", snapshot.Record.Snapshot });
            context.GetType().GetMethod("SendBroadcast", new[] { intentType })!.Invoke(context, new[] { intent });
        }
        finally
        {
            (component as IDisposable)?.Dispose();
            (intent as IDisposable)?.Dispose();
        }
    }
}
