package com.chatwave.app
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val Night = Color(0xFF080B16)
private val Panel = Color(0xFF111A2D)
private val Neon = Color(0xFF8B5CF6)
private val Cyan = Color(0xFF22D3EE)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) { super.onCreate(savedInstanceState); setContent { ChatWaveApp() } }
}
@Composable
fun ChatWaveApp() {
    MaterialTheme(colorScheme = darkColorScheme(background=Night, surface=Panel, primary=Neon, secondary=Cyan)) {
        Column(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF17102D),Night))).padding(24.dp)) {
            Text("〰 ChatWave", color=Color.White, fontSize=27.sp, fontWeight=FontWeight.ExtraBold)
            Text("CONNECT. CHAT. BELONG.", color=Cyan, fontSize=10.sp, letterSpacing=2.sp)
            Spacer(Modifier.height(32.dp))
            Surface(color=Panel, shape=RoundedCornerShape(22.dp), modifier=Modifier.fillMaxWidth()) {
                Column(Modifier.padding(20.dp)) {
                    Text("Welcome to ChatWave", color=Color.White, fontSize=20.sp, fontWeight=FontWeight.Bold)
                    Spacer(Modifier.height(8.dp))
                    Text("Your conversations will live here.", color=Color(0xFF9AA6C2))
                    Spacer(Modifier.height(20.dp))
                    Button(onClick={}, modifier=Modifier.fillMaxWidth()) { Text("Start a conversation") }
                }
            }
            Spacer(Modifier.weight(1f))
            Text("ANDROID PREVIEW • v0.1.0", color=Color(0xFF71809F), fontSize=10.sp, modifier=Modifier.align(Alignment.CenterHorizontally))
        }
    }
}
