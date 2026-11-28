namespace Cinderbox.CloudBridge.Core;

public sealed class SaveCoordinator
{
    private readonly SnapshotPublisher publisher;
    private readonly object sync = new();
    private PendingSave? pending;
    public SaveCoordinator(SnapshotPublisher publisher) => this.publisher = publisher;

    public void Begin(SaveLayout layout, AccountBinding binding)
    {
        // SaveCreating and Saving can describe one transaction. Freeze its earliest binding.
        lock (sync) pending ??= new(layout, binding with { });
    }

    public PublishedSnapshot? Complete(SaveLayout layout, string farm, Action<PublishedSnapshot> notify)
    {
        lock (sync)
        {
            var transaction = pending;
            pending = null; // Also consumes failed publication and duplicate Saved/SaveCreated callbacks.
            if (transaction is null) return null;
            if (transaction.Layout != layout) throw new IOException("Save layout changed during a save transaction.");
            PublishedSnapshot snapshot = publisher.Publish(layout, farm, transaction.Binding);
            notify(snapshot);
            return snapshot;
        }
    }

    private sealed record PendingSave(SaveLayout Layout, AccountBinding Binding);
}
