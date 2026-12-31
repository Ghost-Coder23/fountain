package zw.co.bclabs.academialink

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val Navy = Color(0xFF172B4D)
private val Blue = Color(0xFF356AE6)
private val Canvas = Color(0xFFF5F7FB)
private val Ink = Color(0xFF182230)
private val Muted = Color(0xFF667085)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { AcademiaLinkTheme { AcademiaLinkRoot() } }
    }
}

@Composable
private fun AcademiaLinkTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = Blue, onPrimary = Color.White, background = Canvas,
            surface = Color.White, onSurface = Ink, secondary = Navy
        ),
        content = content
    )
}

@Composable
private fun AcademiaLinkRoot() {
    var server by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var connected by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("Connect to your school's AcademiaLink server to sign in.") }

    if (!connected) {
        Surface(Modifier.fillMaxSize(), color = Canvas) {
            Column(
                Modifier.fillMaxSize().padding(horizontal = 24.dp),
                verticalArrangement = Arrangement.Center
            ) {
                Text("BC.Labs", color = Blue, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                Spacer(Modifier.height(12.dp))
                Text("AcademiaLink", color = Navy, fontWeight = FontWeight.Bold, fontSize = 32.sp)
                Text("Your school, connected.", color = Muted, fontSize = 16.sp)
                Spacer(Modifier.height(28.dp))
                Card(shape = RoundedCornerShape(24.dp), colors = CardDefaults.cardColors(containerColor = Color.White)) {
                    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                        Text("Sign in to your school", fontWeight = FontWeight.SemiBold, fontSize = 19.sp)
                        OutlinedTextField(
                            value = server, onValueChange = { server = it },
                            modifier = Modifier.fillMaxWidth(), singleLine = true,
                            label = { Text("School server address") },
                            placeholder = { Text("https://school.academialink.co.zw") }
                        )
                        OutlinedTextField(
                            value = email, onValueChange = { email = it },
                            modifier = Modifier.fillMaxWidth(), singleLine = true,
                            label = { Text("Email or username") }
                        )
                        OutlinedTextField(
                            value = password, onValueChange = { password = it },
                            modifier = Modifier.fillMaxWidth(), singleLine = true,
                            label = { Text("Password") }
                        )
                        Text(message, color = Muted, fontSize = 12.sp)
                        Button(
                            onClick = {
                                message = if (!server.trim().startsWith("https://") && !server.trim().startsWith("http://"))
                                    "Enter the HTTPS address provided by your school. Local LAN addresses can be enabled by the school administrator."
                                else if (email.isBlank() || password.isBlank())
                                    "Enter your username and password."
                                else
                                    "Mobile sign-in API is being connected to the AcademiaLink backend. No credentials have been sent."
                            },
                            modifier = Modifier.fillMaxWidth().height(52.dp),
                            shape = RoundedCornerShape(14.dp)
                        ) { Text("Continue") }
                        Text("Your school controls your access and permissions.", color = Muted, fontSize = 12.sp)
                    }
                }
            }
        }
    } else {
        MobileWorkspace()
    }
}

private data class MobileModule(val name: String, val subtitle: String, val icon: ImageVector)

@Composable
private fun MobileWorkspace() {
    var selected by remember { mutableStateOf("Home") }
    val modules = listOf(
        MobileModule("Timetable", "Classes and lessons", Icons.Default.CalendarMonth),
        MobileModule("Attendance", "Your attendance workspace", Icons.Default.HowToReg),
        MobileModule("Students", "Authorised learner records", Icons.Default.Groups),
        MobileModule("Results", "Published academic results", Icons.Default.Assessment),
        MobileModule("Fees", "Statements and balances", Icons.Default.ReceiptLong),
        MobileModule("Communication", "School messages", Icons.Default.Chat),
        MobileModule("Learning", "Courses and resources", Icons.Default.MenuBook),
        MobileModule("Transport", "Routes and trip progress", Icons.Default.DirectionsBus)
    )
    Scaffold(
        containerColor = Canvas,
        topBar = {
            Surface(color = Color.White, shadowElevation = 1.dp) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(Modifier.weight(1f)) {
                        Text("AcademiaLink", color = Navy, fontWeight = FontWeight.Bold, fontSize = 20.sp)
                        Text("School workspace", color = Muted, fontSize = 12.sp)
                    }
                    Icon(Icons.Default.NotificationsNone, contentDescription = "Notifications", tint = Navy)
                }
            }
        },
        bottomBar = {
            NavigationBar(containerColor = Color.White) {
                listOf("Home", "My work", "Profile").forEach { item ->
                    NavigationBarItem(
                        selected = selected == item,
                        onClick = { selected = item },
                        icon = {
                            Icon(
                                when (item) {
                                    "Home" -> Icons.Default.Home
                                    "My work" -> Icons.Default.Apps
                                    else -> Icons.Default.Person
                                }, contentDescription = item
                            )
                        },
                        label = { Text(item) }
                    )
                }
            }
        }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(20.dp)) {
            Text("Good day", color = Ink, fontSize = 25.sp, fontWeight = FontWeight.Bold)
            Text("Your authorised school tools in one place.", color = Muted)
            Spacer(Modifier.height(20.dp))
            Card(colors = CardDefaults.cardColors(containerColor = Navy), shape = RoundedCornerShape(20.dp)) {
                Column(Modifier.fillMaxWidth().padding(20.dp)) {
                    Text("Your AcademiaLink workspace", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
                    Spacer(Modifier.height(6.dp))
                    Text("Modules and information will appear here based on your school role and permissions.", color = Color(0xFFD9E2F2), fontSize = 13.sp)
                }
            }
            Spacer(Modifier.height(20.dp))
            Text("Your apps", color = Ink, fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
            Spacer(Modifier.height(12.dp))
            LazyVerticalGrid(
                columns = GridCells.Fixed(2),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                items(modules) { module ->
                    Card(
                        modifier = Modifier.fillMaxWidth().height(126.dp),
                        shape = RoundedCornerShape(18.dp),
                        colors = CardDefaults.cardColors(containerColor = Color.White)
                    ) {
                        Column(Modifier.fillMaxSize().padding(14.dp), verticalArrangement = Arrangement.SpaceBetween) {
                            Icon(module.icon, contentDescription = null, tint = Blue)
                            Column {
                                Text(module.name, fontWeight = FontWeight.SemiBold, color = Ink)
                                Text(module.subtitle, color = Muted, fontSize = 10.sp, lineHeight = 13.sp)
                            }
                        }
                    }
                }
            }
        }
    }
}
