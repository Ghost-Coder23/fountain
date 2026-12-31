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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import zw.co.bclabs.academialink.data.AcademiaLinkDatabase
import zw.co.bclabs.academialink.data.MobileApi
import zw.co.bclabs.academialink.data.SessionStore
import zw.co.bclabs.academialink.data.MobileIdentity
import zw.co.bclabs.academialink.sync.MobileSyncScheduler
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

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
    val context = LocalContext.current
    val api = remember { MobileApi(context) }
    val scope = rememberCoroutineScope()
    var server by remember { mutableStateOf("") }
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var identity by remember { mutableStateOf<MobileIdentity?>(null) }
    var loading by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("Sign in securely using your school's AcademiaLink account.") }

    val signedIn = identity
    if (signedIn != null) {
        MobileWorkspace(signedIn) {
            scope.launch {
                loading = true
                try {
                    withContext(Dispatchers.IO) {
                        val userId = SessionStore(context).userId()
                        api.signOut(server)
                        val dao = AcademiaLinkDatabase.get(context).mobileDao()
                        dao.clearUserCache(userId)
                        dao.clearUserOutbox(userId)
                    }
                    MobileSyncScheduler.cancel(context)
                    identity = null
                    message = "You have signed out securely."
                } catch (error: Exception) {
                    message = error.message ?: "Unable to sign out."
                } finally {
                    loading = false
                }
            }
        }
    } else {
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
                            placeholder = { Text("https://school.academialink.co.zw") },
                            enabled = !loading
                        )
                        OutlinedTextField(
                            value = username, onValueChange = { username = it },
                            modifier = Modifier.fillMaxWidth(), singleLine = true,
                            label = { Text("Email or username") },
                            enabled = !loading
                        )
                        OutlinedTextField(
                            value = password, onValueChange = { password = it },
                            modifier = Modifier.fillMaxWidth(), singleLine = true,
                            label = { Text("Password") },
                            enabled = !loading
                        )
                        Text(message, color = if (message.startsWith("Unable") || message.startsWith("Use")) MaterialTheme.colorScheme.error else Muted, fontSize = 12.sp)
                        Button(
                            onClick = {
                                if (!server.trim().startsWith("https://")) {
                                    message = "Use the secure HTTPS address provided by your school."
                                } else if (username.isBlank() || password.isBlank()) {
                                    message = "Enter your username and password."
                                } else {
                                    scope.launch {
                                        loading = true
                                        message = "Connecting securely to your school..."
                                        try {
                                            identity = withContext(Dispatchers.IO) {
                                                api.signIn(server, username, password)
                                            }
                                            MobileSyncScheduler.schedule(context)
                                            password = ""
                                        } catch (error: Exception) {
                                            message = error.message ?: "Unable to sign in. Check your connection and try again."
                                        } finally {
                                            loading = false
                                        }
                                    }
                                }
                            },
                            enabled = !loading,
                            modifier = Modifier.fillMaxWidth().height(52.dp),
                            shape = RoundedCornerShape(14.dp)
                        ) {
                            if (loading) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(20.dp),
                                    color = Color.White,
                                    strokeWidth = 2.dp
                                )
                            } else Text("Sign in")
                        }
                        Text("Access is controlled by your school's roles, campus assignments and installed apps.", color = Muted, fontSize = 12.sp)
                    }
                }
            }
        }
    }
}

private data class AppTile(val key: String, val name: String, val icon: ImageVector)

private fun iconFor(key: String): ImageVector = when (key) {
    "students", "portals" -> Icons.Default.Groups
    "academics", "timetable" -> Icons.Default.CalendarMonth
    "attendance" -> Icons.Default.HowToReg
    "examinations", "reports" -> Icons.Default.Assessment
    "fees", "basic-finance", "accounting" -> Icons.Default.ReceiptLong
    "communication", "notifications" -> Icons.Default.Chat
    "lms", "library" -> Icons.Default.MenuBook
    "transport" -> Icons.Default.DirectionsBus
    "hr-payroll", "hr" -> Icons.Default.Badge
    "assets-maintenance", "inventory" -> Icons.Default.Inventory2
    "hostel" -> Icons.Default.Hotel
    "canteen" -> Icons.Default.Restaurant
    "discipline" -> Icons.Default.Policy
    "ai" -> Icons.Default.AutoAwesome
    "audit" -> Icons.Default.FactCheck
    "settings", "users" -> Icons.Default.Settings
    else -> Icons.Default.Apps
}

@Composable
private fun MobileWorkspace(identity: MobileIdentity, onSignOut: () -> Unit) {
    val tiles = identity.modules.map {
        AppTile(
            key = it.key,
            name = if (it.key == "transport" && identity.driverAccess) "Driver & Transport" else it.label,
            icon = iconFor(it.key)
        )
    }.toMutableList()
    if (identity.driverAccess && tiles.none { it.key == "transport" }) {
        tiles.add(AppTile("transport", "Driver Tracking", Icons.Default.DirectionsBus))
    }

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
                        Text(identity.schoolName, color = Muted, fontSize = 12.sp)
                    }
                    IconButton(onClick = onSignOut) {
                        Icon(Icons.Default.Logout, contentDescription = "Sign out", tint = Navy)
                    }
                }
            }
        }
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(20.dp)) {
            Text("Hello, ${identity.displayName}", color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Bold)
            Text(identity.role.replace('_', ' ').replaceFirstChar { it.uppercase() }, color = Muted)
            Spacer(Modifier.height(20.dp))
            Card(colors = CardDefaults.cardColors(containerColor = Navy), shape = RoundedCornerShape(20.dp)) {
                Column(Modifier.fillMaxWidth().padding(20.dp)) {
                    Text("Your school workspace", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Only apps enabled for your account are shown. Your school remains the source of truth.",
                        color = Color(0xFFD9E2F2), fontSize = 13.sp
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
            Text("Your apps", color = Ink, fontWeight = FontWeight.SemiBold, fontSize = 18.sp)
            Spacer(Modifier.height(12.dp))
            if (tiles.isEmpty()) {
                Text("No mobile apps are currently enabled for this account. Contact your school administrator.", color = Muted)
            } else {
                LazyVerticalGrid(
                    columns = GridCells.Fixed(2),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    items(tiles) { tile ->
                        Card(
                            modifier = Modifier.fillMaxWidth().height(126.dp),
                            shape = RoundedCornerShape(18.dp),
                            colors = CardDefaults.cardColors(containerColor = Color.White)
                        ) {
                            Column(Modifier.fillMaxSize().padding(14.dp), verticalArrangement = Arrangement.SpaceBetween) {
                                Icon(tile.icon, contentDescription = null, tint = Blue)
                                Text(tile.name, fontWeight = FontWeight.SemiBold, color = Ink)
                            }
                        }
                    }
                }
            }
        }
    }
}
