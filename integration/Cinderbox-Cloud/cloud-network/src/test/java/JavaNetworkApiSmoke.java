import android.content.Context;
import com.sync.cinderbox.cloud.core.RemoteStore;
import com.sync.cinderbox.cloud.network.CloudFile;
import com.sync.cinderbox.cloud.network.NetworkFacade;
import java.io.File;
import java.util.List;

/** Compile-only contract test for the host's Java UI and worker. Never instantiated. */
final class JavaNetworkApiSmoke {
    static void compileOnly(Context context, File isolatedRoot) throws Exception {
        NetworkFacade.Listener listener = new NetworkFacade.Listener() {
            public void onState(String state, String message) {}
            public void onAuth(String steamId, String accountName) {}
            public void onGuard(String kind, String detail) {}
            public void onQr(String url) {}
            public void onError(String code, String message) {}
        };
        NetworkFacade facade = new NetworkFacade(context, isolatedRoot, listener);
        String id = facade.getSteamId();
        boolean state = facade.isAuthenticated() || facade.hasSavedSession() || facade.isBusy();
        facade.login("compile-only", "not-a-real-password");
        facade.loginQr();
        facade.restoreSession();
        boolean guard = facade.submitGuard("12345") || facade.approveDevice(true);
        facade.cancelLogin();
        List<CloudFile> files = facade.listFarmFiles();
        for (CloudFile file : files) {
            String values = file.getPath() + file.getSha1() + file.getFarm() + file.getBaseName();
            long metadata = file.getSize() + file.getTimestamp();
            byte[] bytes = facade.download(file.getPath());
            facade.upload(file.getPath(), bytes);
        }
        RemoteStore remote = facade.asRemoteStore();
        facade.logout();
        facade.close();
    }
}
