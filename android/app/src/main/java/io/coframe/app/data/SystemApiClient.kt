package io.coframe.app.data

import java.io.IOException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject

class HttpBackendGateway(
    private val client: OkHttpClient = OkHttpClient(),
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
) : BackendGateway {
    override suspend fun inspect(baseUrl: String): BackendSnapshot = withContext(ioDispatcher) {
        val root = baseUrl.trim().trimEnd('/').toHttpUrlOrNull()
            ?: return@withContext BackendSnapshot(
                backendReachable = false,
                databaseReady = null,
                errorMessage = "服务器地址格式无效",
            )

        try {
            val healthResponse = execute(root.newBuilder().addPathSegments("health").build())
            if (healthResponse.code !in 200..299) {
                return@withContext BackendSnapshot(
                    backendReachable = false,
                    databaseReady = null,
                    errorMessage = "无法连接 CoFrame 后端",
                )
            }
            val health = parseHealth(healthResponse.body)
            val ready = try {
                val readyResponse = execute(root.newBuilder().addPathSegments("ready").build())
                parseReady(readyResponse.body)
            } catch (error: IOException) {
                null
            }
            val infoResponse = execute(
                root.newBuilder().addPathSegments("api/v1/system/info").build(),
            )
            val info = if (infoResponse.code in 200..299) parseSystemInfo(infoResponse.body) else null
            BackendSnapshot(
                backendReachable = true,
                databaseReady = ready?.database?.let { it == "available" },
                health = health,
                ready = ready,
                systemInfo = info,
            )
        } catch (error: IOException) {
            BackendSnapshot(
                backendReachable = false,
                databaseReady = null,
                errorMessage = error.message ?: "网络请求失败",
            )
        } catch (error: IllegalArgumentException) {
            BackendSnapshot(
                backendReachable = false,
                databaseReady = null,
                errorMessage = "服务器返回了无法解析的数据",
            )
        }
    }

    private fun execute(url: okhttp3.HttpUrl): HttpResult {
        val request = Request.Builder().url(url).get().build()
        client.newCall(request).execute().use { response ->
            return HttpResult(response.code, response.body?.string().orEmpty())
        }
    }
}

private data class HttpResult(val code: Int, val body: String)

fun parseHealth(json: String): HealthPayload {
    val value = JSONObject(json)
    return HealthPayload(
        name = value.optString("name").ifBlank { null },
        version = value.optString("version").ifBlank { null },
        status = value.optString("status").ifBlank { null },
    )
}

fun parseReady(json: String): ReadyPayload {
    val value = JSONObject(json)
    return ReadyPayload(
        status = value.optString("status").ifBlank { null },
        database = value.optString("database").ifBlank { null },
        databaseVersion = value.optString("database_version").ifBlank { null },
    )
}

fun parseSystemInfo(json: String): SystemInfoPayload {
    val value = JSONObject(json)
    return SystemInfoPayload(
        projectName = value.optString("project_name").ifBlank { null },
        applicationVersion = value.optString("application_version").ifBlank { null },
        phase = value.optString("phase").ifBlank { null },
        apiVersion = value.optString("api_version").ifBlank { null },
        contractVersion = value.optString("contract_version").ifBlank { null },
    )
}

fun normalizeBaseUrl(value: String): String? {
    val url = value.trim().trimEnd('/').toHttpUrlOrNull() ?: return null
    return if (url.scheme == "http" || url.scheme == "https") url.toString().trimEnd('/') else null
}
