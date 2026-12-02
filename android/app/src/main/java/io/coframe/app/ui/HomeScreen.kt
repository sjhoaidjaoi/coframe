package io.coframe.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle

@Composable
fun CoFrameHomeScreen(viewModel: MainViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    HomeContent(
        state = state,
        onServerUrlChange = viewModel::updateServerUrl,
        onSaveAndRefresh = viewModel::saveAndRefresh,
        onRefresh = viewModel::refresh,
    )
}

@Composable
fun HomeContent(
    state: MainUiState,
    onServerUrlChange: (String) -> Unit,
    onSaveAndRefresh: () -> Unit,
    onRefresh: () -> Unit,
) {
    Surface(
        modifier = Modifier.fillMaxSize(),
        color = Color(0xFFF7F3EC),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(
                text = "同幕 CoFrame",
                style = MaterialTheme.typography.headlineLarge,
                fontWeight = FontWeight.Bold,
            )
            Text(
                text = "让共同经历成为共同创作",
                style = MaterialTheme.typography.titleMedium,
                color = Color(0xFF6B5D4F),
            )
            Text(
                text = "Phase 02.1 · 媒体导入与探测",
                style = MaterialTheme.typography.labelLarge,
            )

            OutlinedTextField(
                value = state.serverUrl,
                onValueChange = onServerUrlChange,
                modifier = Modifier
                    .fillMaxWidth()
                    .testTag("server-url-input"),
                label = { Text("开发环境服务器地址") },
                singleLine = true,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                OutlinedButton(
                    onClick = onSaveAndRefresh,
                    enabled = !state.isLoading,
                ) {
                    Text("保存并检测")
                }
                Button(
                    onClick = onRefresh,
                    modifier = Modifier.testTag("retry-button"),
                    enabled = !state.isLoading,
                ) {
                    Text("重新检测")
                }
            }

            if (state.isLoading) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    CircularProgressIndicator(modifier = Modifier.height(24.dp))
                    Text("正在访问真实后端与 MySQL…")
                }
            }

            StatusCard(
                label = "后端进程",
                status = state.backendStatus,
                modifier = Modifier.testTag("backend-status"),
            )
            StatusCard(
                label = "MySQL 就绪",
                status = state.databaseStatus,
                modifier = Modifier.testTag("database-status"),
            )

            InfoLine("API 版本", state.apiVersion)
            InfoLine("契约版本", state.contractVersion)
            InfoLine("MySQL 版本", state.databaseVersion)

            state.errorMessage?.let {
                Text(
                    text = it,
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            Spacer(Modifier.height(20.dp))
        }
    }
}

@Composable
private fun StatusCard(
    label: String,
    status: ConnectionStatus,
    modifier: Modifier = Modifier,
) {
    val (text, color) = when (status) {
        ConnectionStatus.CHECKING -> "检测中" to Color(0xFF6750A4)
        ConnectionStatus.AVAILABLE -> "可用" to Color(0xFF1B6E3A)
        ConnectionStatus.UNAVAILABLE -> "不可用" to Color(0xFFB3261E)
        ConnectionStatus.UNKNOWN -> "未知" to Color(0xFF6B5D4F)
    }
    Row(
        modifier = modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, fontWeight = FontWeight.Medium)
        Text(text, color = color, fontWeight = FontWeight.Bold)
    }
}

@Composable
private fun InfoLine(label: String, value: String) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, color = Color(0xFF6B5D4F))
        Text(value)
    }
}
