package io.coframe.app.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import io.coframe.app.data.BackendGateway
import io.coframe.app.data.BackendSnapshot
import io.coframe.app.data.ServerSettings
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

enum class ConnectionStatus {
    CHECKING,
    AVAILABLE,
    UNAVAILABLE,
    UNKNOWN,
}

data class MainUiState(
    val serverUrl: String = "",
    val backendStatus: ConnectionStatus = ConnectionStatus.CHECKING,
    val databaseStatus: ConnectionStatus = ConnectionStatus.CHECKING,
    val apiVersion: String = "—",
    val contractVersion: String = "—",
    val databaseVersion: String = "—",
    val errorMessage: String? = null,
) {
    val isLoading: Boolean
        get() = backendStatus == ConnectionStatus.CHECKING ||
            databaseStatus == ConnectionStatus.CHECKING
}

class MainViewModel(
    private val gateway: BackendGateway,
    private val settings: ServerSettings,
) : ViewModel() {
    private val mutableState = MutableStateFlow(
        MainUiState(serverUrl = settings.loadBaseUrl()),
    )
    val state: StateFlow<MainUiState> = mutableState.asStateFlow()
    private var checkJob: Job? = null

    init {
        refresh()
    }

    fun updateServerUrl(value: String) {
        mutableState.value = mutableState.value.copy(serverUrl = value)
    }

    fun saveAndRefresh() {
        settings.saveBaseUrl(mutableState.value.serverUrl)
        mutableState.value = mutableState.value.copy(serverUrl = settings.loadBaseUrl())
        refresh()
    }

    fun refresh() {
        checkJob?.cancel()
        val baseUrl = mutableState.value.serverUrl
        mutableState.value = mutableState.value.copy(
            backendStatus = ConnectionStatus.CHECKING,
            databaseStatus = ConnectionStatus.CHECKING,
            errorMessage = null,
        )
        checkJob = viewModelScope.launch {
            try {
                applySnapshot(gateway.inspect(baseUrl))
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                applySnapshot(
                    BackendSnapshot(
                        backendReachable = false,
                        databaseReady = null,
                        errorMessage = error.message ?: "检测失败",
                    ),
                )
            }
        }
    }

    private fun applySnapshot(snapshot: BackendSnapshot) {
        val backend = if (snapshot.backendReachable) {
            ConnectionStatus.AVAILABLE
        } else {
            ConnectionStatus.UNAVAILABLE
        }
        val database = when (snapshot.databaseReady) {
            true -> ConnectionStatus.AVAILABLE
            false -> ConnectionStatus.UNAVAILABLE
            null -> ConnectionStatus.UNKNOWN
        }
        mutableState.value = mutableState.value.copy(
            backendStatus = backend,
            databaseStatus = database,
            apiVersion = snapshot.systemInfo?.apiVersion ?: "—",
            contractVersion = snapshot.systemInfo?.contractVersion ?: "—",
            databaseVersion = snapshot.ready?.databaseVersion ?: "—",
            errorMessage = snapshot.errorMessage,
        )
    }

    companion object {
        fun provideFactory(
            gateway: BackendGateway,
            settings: ServerSettings,
        ): ViewModelProvider.Factory = object : ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T {
                if (modelClass.isAssignableFrom(MainViewModel::class.java)) {
                    return MainViewModel(gateway, settings) as T
                }
                throw IllegalArgumentException("Unknown ViewModel class: ${modelClass.name}")
            }
        }
    }
}
