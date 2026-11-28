package com.sync.cinderbox.cloud;

import android.os.*;
final class CloudIpc {
    static final int REQUEST=100, RESPONSE=101, EVENT=102;
    static Message request(String op, Bundle args, Messenger reply) {
        Message m=Message.obtain(null,REQUEST);
        Bundle b=args==null?new Bundle():new Bundle(args); b.putString("op",op);
        m.setData(b);m.replyTo=reply;return m;
    }
    static void send(Messenger target,int what,Bundle data) {
        if(target==null)return;
        try {Message m=Message.obtain(null,what);m.setData(data);target.send(m);}catch(RemoteException ignored){}
    }
    static Bundle result(String op,String status,String text) {
        Bundle b=new Bundle();b.putString("op",op);b.putString("status",status);b.putString("message",text);return b;
    }
}
