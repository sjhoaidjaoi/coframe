package io.coframe.app.data

interface BackendGateway {
    suspend fun inspect(baseUrl: String): BackendSnapshot
}
