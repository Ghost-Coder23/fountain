package zw.co.bclabs.academialink

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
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
import androidx.core.content.ContextCompat
import zw.co.bclabs.academialink.data.AcademiaLinkDatabase
import zw.co.bclabs.academialink.data.MobileApi
import zw.co.bclabs.academialink.data.SessionStore
import zw.co.bclabs.academialink.data.MobileIdentity
import zw.co.bclabs.academialink.sync.MobileSyncScheduler
import zw.co.bclabs.academialink.transport.DriverLocationService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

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

    LaunchedEffect(Unit) {
        val savedServer = SessionStore(context).serverUrl()
        if (savedServer.isNotBlank()) {
            server = savedServer
            loading = true
            message = "Restoring your secure school session..."
            try {
                identity = withContext(Dispatchers.IO) { api.restoreSession() }
                if (identity != null) MobileSyncScheduler.schedule(context)
            } catch (error: Exception) {
                message = error.message ?: "Connect to the internet to validate your saved session."
            } finally {
                loading = false
            }
        }
    }

    val signedIn = identity
    if (signedIn != null) {
        MobileWorkspace(signedIn, api) {
            scope.launch {
                loading = true
                try {
                    withContext(Dispatchers.IO) {
                        val userId = SessionStore(context).userId()
                        api.signOut(server)
                        val dao = AcademiaLinkDatabase.get(context).mobileDao()
                        dao.clearUserCache(userId)
                        dao.clearUserOutbox(userId)
                        SessionStore(context).clearActiveTrip()
                    }
                    context.stopService(Intent(context, DriverLocationService::class.java))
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
private fun MobileWorkspace(identity: MobileIdentity, api: MobileApi, onSignOut: () -> Unit) {
    var selectedApp by remember { mutableStateOf<String?>(null) }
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
                    if (selectedApp != null) {
                        IconButton(onClick = { selectedApp = null }) {
                            Icon(Icons.Default.ArrowBack, contentDescription = "Back", tint = Navy)
                        }
                    }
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
        when {
            selectedApp == "transport" && identity.driverAccess -> {
                DriverWorkspace(api, Modifier.fillMaxSize().padding(padding))
            }
            selectedApp != null -> {
                Column(Modifier.fillMaxSize().padding(padding).padding(24.dp)) {
                    Text(tiles.firstOrNull { it.key == selectedApp }?.name ?: selectedApp.orEmpty(), fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Ink)
                    Spacer(Modifier.height(8.dp))
                    Text("This mobile workspace is being connected to the live AcademiaLink module. Use the web ERP for this module until its mobile workflows are released.", color = Muted)
                }
            }
            else -> {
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
                                    modifier = Modifier.fillMaxWidth().height(126.dp).clickable { selectedApp = tile.key },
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
    }
}

@Composable
private fun DriverWorkspace(api: MobileApi, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var trips by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var message by remember { mutableStateOf("Checking your assigned trips...") }
    var tracking by remember { mutableStateOf(false) }
    var selectedRunId by remember { mutableStateOf("") }

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        if (grants.values.all { it }) {
            val runId = selectedRunId
            if (runId.isNotBlank()) {
                SessionStore(context).saveActiveTrip(runId)
                val intent = Intent(context, DriverLocationService::class.java)
                    .putExtra(DriverLocationService.EXTRA_RUN_ID, runId)
                ContextCompat.startForegroundService(context, intent)
                tracking = true
                message = "Location sharing is active for your assigned trip. You can leave the app open or switch screens."
            }
        } else {
            message = "Location and notification permissions are required to share trip progress."
        }
    }

    LaunchedEffect(Unit) {
        loading = true
        try {
            trips = withContext(Dispatchers.IO) { api.activeDriverTrips() }
            message = if (trips.isEmpty()) "No active trip is currently assigned to your driver account." else "Select your active trip to share its progress."
        } catch (error: Exception) {
            message = error.message ?: "Unable to load assigned trips."
        } finally {
            loading = false
        }
    }

    Column(modifier.padding(20.dp)) {
        Text("Driver workspace", color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Bold)
        Text("Only trips assigned to your signed-in driver account appear here.", color = Muted)
        Spacer(Modifier.height(16.dp))
        if (loading) {
            CircularProgressIndicator()
        } else if (trips.isEmpty()) {
            Text(message, color = Muted)
        } else {
            trips.forEach { trip ->
                val runId = trip.optString("id")
                Card(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
                    shape = RoundedCornerShape(18.dp),
                    colors = CardDefaults.cardColors(containerColor = Color.White)
                ) {
                    Column(Modifier.padding(16.dp)) {
                        Text(trip.optString("route_name"), color = Ink, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
                        Text("${trip.optString("vehicle_registration")} • ${trip.optString("campus")}", color = Muted, fontSize = 13.sp)
                        Text("${trip.optString("service_date")} • ${trip.optString("direction")}", color = Muted, fontSize = 12.sp)
                        Spacer(Modifier.height(12.dp))
                        Button(
                            onClick = {
                                selectedRunId = runId
                                val requested = mutableListOf(
                                    Manifest.permission.ACCESS_FINE_LOCATION,
                                    Manifest.permission.ACCESS_COARSE_LOCATION
                                )
                                if (Build.VERSION.SDK_INT >= 33) requested.add(Manifest.permission.POST_NOTIFICATIONS)
                                permissionLauncher.launch(requested.toTypedArray())
                            },
                            modifier = Modifier.fillMaxWidth(),
                            enabled = !tracking
                        ) { Text("Start background location sharing") }
                    }
                }
            }
        }
        if (tracking) {
            Button(
                onClick = {
                    context.stopService(Intent(context, DriverLocationService::class.java))
                    SessionStore(context).clearActiveTrip()
                    tracking = false
                    message = "Location sharing stopped."
                },
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFB42318))
            ) { Text("Stop location sharing") }
        }
        Spacer(Modifier.height(8.dp))
        Text(message, color = Muted, fontSize = 12.sp)
        TextButton(onClick = {
            scope.launch {
                loading = true
                try {
                    trips = withContext(Dispatchers.IO) { api.activeDriverTrips() }
                    message = if (trips.isEmpty()) "No active trip is currently assigned." else "Assigned trips refreshed."
                } catch (error: Exception) {
                    message = error.message ?: "Unable to refresh trips."
                } finally {
                    loading = false
                }
            }
        }) { Text("Refresh assigned trips") }
    }
}
