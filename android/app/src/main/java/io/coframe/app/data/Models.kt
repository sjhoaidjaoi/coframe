package io.coframe.app.data

data class HealthPayload(
    val name: String?,
    val version: String?,
    val status: String?,
)

data class ReadyPayload(
    val status: String?,
    val database: String?,
    val databaseVersion: String?,
)

data class SystemInfoPayload(
    val projectName: String?,
    val applicationVersion: String?,
    val phase: String?,
    val apiVersion: String?,
    val contractVersion: String?,
)

data class BackendSnapshot(
    val backendReachable: Boolean,
    val databaseReady: Boolean?,
    val health: HealthPayload? = null,
    val ready: ReadyPayload? = null,
    val systemInfo: SystemInfoPayload? = null,
    val errorMessage: String? = null,
)
