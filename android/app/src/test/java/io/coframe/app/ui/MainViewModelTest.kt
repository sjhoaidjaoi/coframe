package io.coframe.app.ui

import io.coframe.app.data.BackendGateway
import io.coframe.app.data.BackendSnapshot
import io.coframe.app.data.HealthPayload
import io.coframe.app.data.ReadyPayload
import io.coframe.app.data.ServerSettings
import io.coframe.app.data.SystemInfoPayload
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MainViewModelTest {
    private val dispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun backendAndDatabaseStatusAreIndependent() = runTest(dispatcher) {
        val viewModel = MainViewModel(
            gateway = FakeGateway(
                BackendSnapshot(
                    backendReachable = true,
                    databaseReady = false,
                    health = HealthPayload("CoFrame API", "0.1.0", "alive"),
                    ready = ReadyPayload("not_ready", "unavailable", null),
                ),
            ),
            settings = FakeSettings(),
        )
        advanceUntilIdle()

        assertEquals(ConnectionStatus.AVAILABLE, viewModel.state.value.backendStatus)
        assertEquals(ConnectionStatus.UNAVAILABLE, viewModel.state.value.databaseStatus)
    }

    @Test
    fun networkFailureMarksBackendUnavailable() = runTest(dispatcher) {
        val viewModel = MainViewModel(
            gateway = FakeGateway(
                BackendSnapshot(
                    backendReachable = false,
                    databaseReady = null,
                    errorMessage = "network unavailable",
                ),
            ),
            settings = FakeSettings(),
        )
        advanceUntilIdle()

        assertEquals(ConnectionStatus.UNAVAILABLE, viewModel.state.value.backendStatus)
        assertEquals(ConnectionStatus.UNKNOWN, viewModel.state.value.databaseStatus)
        assertEquals("network unavailable", viewModel.state.value.errorMessage)
    }

    @Test
    fun successfulResponsePopulatesApiAndDatabaseVersions() = runTest(dispatcher) {
        val viewModel = MainViewModel(
            gateway = FakeGateway(
                BackendSnapshot(
                    backendReachable = true,
                    databaseReady = true,
                    health = HealthPayload("CoFrame API", "0.1.0", "alive"),
                    ready = ReadyPayload("ready", "available", "8.0.46"),
                    systemInfo = SystemInfoPayload(
                        projectName = "同幕 CoFrame",
                        applicationVersion = "0.1.0",
                        phase = "Phase 02.0",
                        apiVersion = "v1",
                        contractVersion = "coframe.contracts/v1",
                    ),
                ),
            ),
            settings = FakeSettings(),
        )
        advanceUntilIdle()

        assertEquals(ConnectionStatus.AVAILABLE, viewModel.state.value.backendStatus)
        assertEquals(ConnectionStatus.AVAILABLE, viewModel.state.value.databaseStatus)
        assertEquals("v1", viewModel.state.value.apiVersion)
        assertEquals("8.0.46", viewModel.state.value.databaseVersion)
    }
}

private class FakeGateway(private val snapshot: BackendSnapshot) : BackendGateway {
    override suspend fun inspect(baseUrl: String): BackendSnapshot = snapshot
}

private class FakeSettings : ServerSettings {
    private var baseUrl = "http://10.0.2.2:8000"

    override fun loadBaseUrl(): String = baseUrl

    override fun saveBaseUrl(value: String) {
        baseUrl = value
    }
}
