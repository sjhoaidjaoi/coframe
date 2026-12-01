package io.coframe.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SystemApiClientTest {
    @Test
    fun parsesHealthReadyAndSystemInfo() {
        val health = parseHealth("""{"name":"CoFrame API","version":"0.1.0","status":"alive"}""")
        val ready = parseReady(
            """{"status":"ready","database":"available","database_version":"8.0.46"}""",
        )
        val info = parseSystemInfo(
            """
            {
              "project_name":"同幕 CoFrame",
              "application_version":"0.1.0",
              "phase":"Phase 02.0",
              "api_version":"v1",
              "contract_version":"coframe.contracts/v1"
            }
            """.trimIndent(),
        )

        assertEquals("alive", health.status)
        assertEquals("available", ready.database)
        assertEquals("8.0.46", ready.databaseVersion)
        assertEquals("v1", info.apiVersion)
        assertEquals("Phase 02.0", info.phase)
    }

    @Test
    fun rejectsInvalidServerAddress() {
        assertNull(normalizeBaseUrl("not-a-url"))
        assertEquals("http://10.0.2.2:8000", normalizeBaseUrl("http://10.0.2.2:8000/"))
    }
}
