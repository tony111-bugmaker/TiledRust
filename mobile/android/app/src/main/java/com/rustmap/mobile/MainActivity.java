package com.rustmap.mobile;

import android.os.Bundle;

import com.getcapacitor.BridgeActivity;
import com.rustmap.mobile.plugins.SafFilePlugin;

public class MainActivity extends BridgeActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        // Bridge 在 super.onCreate() 内构建，注册必须在此之前
        registerPlugin(SafFilePlugin.class);
        super.onCreate(savedInstanceState);
    }
}
