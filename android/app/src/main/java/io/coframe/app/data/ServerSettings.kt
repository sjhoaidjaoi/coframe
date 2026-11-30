package io.coframe.app.data

import android.content.Context
import androidx.core.content.edit
import io.coframe.app.BuildConfig

interface ServerSettings {
    fun loadBaseUrl(): String

    fun saveBaseUrl(value: String)
}

class SharedPreferencesServerSettings(context: Context) : ServerSettings {
    private val preferences = context.getSharedPreferences("coframe_settings", Context.MODE_PRIVATE)

    override fun loadBaseUrl(): String {
        return preferences.getString("api_base_url", BuildConfig.DEFAULT_API_BASE_URL)
            ?.takeIf { it.isNotBlank() }
            ?: BuildConfig.DEFAULT_API_BASE_URL
    }

    override fun saveBaseUrl(value: String) {
        preferences.edit {
            putString("api_base_url", value.trim().trimEnd('/'))
        }
    }
}
