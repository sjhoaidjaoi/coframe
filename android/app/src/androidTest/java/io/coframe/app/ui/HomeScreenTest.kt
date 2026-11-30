package io.coframe.app.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import org.junit.Rule
import org.junit.Test

class HomeScreenTest {
    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun separatesBackendAndDatabaseStatus() {
        composeRule.setContent {
            HomeContent(
                state = MainUiState(
                    serverUrl = "http://10.0.2.2:8000",
                    backendStatus = ConnectionStatus.AVAILABLE,
                    databaseStatus = ConnectionStatus.UNAVAILABLE,
                ),
                onServerUrlChange = {},
                onSaveAndRefresh = {},
                onRefresh = {},
            )
        }

        composeRule.onNodeWithText("同幕 CoFrame").assertIsDisplayed()
        composeRule.onNodeWithTag("backend-status").assertIsDisplayed()
        composeRule.onNodeWithTag("database-status").assertIsDisplayed()
    }
}
