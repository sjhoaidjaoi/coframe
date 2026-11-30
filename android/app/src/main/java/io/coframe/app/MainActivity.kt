package io.coframe.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.viewmodel.compose.viewModel
import io.coframe.app.data.HttpBackendGateway
import io.coframe.app.data.SharedPreferencesServerSettings
import io.coframe.app.ui.CoFrameHomeScreen
import io.coframe.app.ui.MainViewModel
import io.coframe.app.ui.theme.CoFrameTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val settings = SharedPreferencesServerSettings(this)
        val gateway = HttpBackendGateway()
        setContent {
            CoFrameTheme {
                val viewModel: MainViewModel = viewModel(
                    factory = MainViewModel.provideFactory(gateway, settings),
                )
                CoFrameHomeScreen(viewModel)
            }
        }
    }
}
