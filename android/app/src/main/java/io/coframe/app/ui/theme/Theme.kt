package io.coframe.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val CoFrameColors = lightColorScheme(
    primary = Color(0xFF5D4037),
    secondary = Color(0xFF00695C),
    background = Color(0xFFF7F3EC),
    surface = Color(0xFFFFFBF6),
)

@Composable
fun CoFrameTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = CoFrameColors,
        content = content,
    )
}
