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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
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
import zw.co.bclabs.academialink.data.CachedRecord
import zw.co.bclabs.academialink.data.MobileApi
import zw.co.bclabs.academialink.data.AttendanceSubmission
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
    var serverConfigured by remember { mutableStateOf(false) }
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var identity by remember { mutableStateOf<MobileIdentity?>(null) }
    var loading by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("Sign in securely using your school's AcademiaLink account.") }

    LaunchedEffect(Unit) {
        val savedServer = SessionStore(context).serverUrl()
        if (savedServer.isNotBlank()) {
            server = savedServer
            serverConfigured = true
            loading = true
            message = "Restoring your secure school session..."
            try {
                identity = withContext(Dispatchers.IO) { api.restoreSession() }
                if (identity?.isOffline == false) MobileSyncScheduler.schedule(context)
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
                        if (!serverConfigured) {
                            OutlinedTextField(
                                value = server, onValueChange = { server = it },
                                modifier = Modifier.fillMaxWidth(), singleLine = true,
                                label = { Text("School server address") },
                                placeholder = { Text("https://school.academialink.co.zw") },
                                enabled = !loading
                            )
                        } else {
                            Text("School server saved on this device", color = Muted, fontSize = 12.sp)
                            TextButton(
                                onClick = { serverConfigured = false; server = "" },
                                enabled = !loading,
                                contentPadding = PaddingValues(0.dp)
                            ) { Text("Change school") }
                        }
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
                                                SessionStore(context).saveServerAddress(server)
                                                api.signIn(server, username, password)
                                            }
                                            serverConfigured = true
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

private fun schoolColor(value: String, fallback: Color): Color = try {
    Color(android.graphics.Color.parseColor(value))
} catch (_: Exception) { fallback }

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

    val schoolPrimary = schoolColor(identity.primaryColor, Blue)
    val schoolSecondary = schoolColor(identity.secondaryColor, Navy)
    val schoolAccent = schoolColor(identity.accentColor, Blue)
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = schoolPrimary, onPrimary = Color.White, secondary = schoolSecondary,
            tertiary = schoolAccent, background = Canvas, surface = Color.White, onSurface = Ink
        )
    ) {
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
                            Icon(Icons.Default.ArrowBack, contentDescription = "Back", tint = schoolSecondary)
                        }
                    }
                    Column(Modifier.weight(1f)) {
                        Text("AcademiaLink", color = schoolSecondary, fontWeight = FontWeight.Bold, fontSize = 20.sp)
                        Text(if (identity.isOffline) "${identity.schoolName} • Offline read-only" else identity.schoolName, color = Muted, fontSize = 12.sp)
                    }
                    IconButton(onClick = onSignOut) {
                        Icon(Icons.Default.Logout, contentDescription = "Sign out", tint = schoolSecondary)
                    }
                }
            }
        }
    ) { padding ->
        when {
            selectedApp == "transport" && identity.driverAccess -> {
                DriverWorkspace(api, Modifier.fillMaxSize().padding(padding))
            }
            selectedApp == "attendance" && identity.role == "teacher" && !identity.isOffline -> {
                AttendanceCaptureScreen(api, Modifier.fillMaxSize().padding(padding))
            }
            selectedApp != null -> {
                ModuleDataScreen(
                    moduleKey = selectedApp.orEmpty(),
                    title = tiles.firstOrNull { it.key == selectedApp }?.name ?: selectedApp.orEmpty(),
                    modifier = Modifier.fillMaxSize().padding(padding)
                )
            }
            else -> {
                Column(Modifier.fillMaxSize().padding(padding).padding(20.dp)) {
                    Text("Hello, ${identity.displayName}", color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Bold)
                    Text(identity.role.replace('_', ' ').replaceFirstChar { it.uppercase() }, color = Muted)
                    Spacer(Modifier.height(20.dp))
                    Card(colors = CardDefaults.cardColors(containerColor = schoolSecondary), shape = RoundedCornerShape(20.dp)) {
                        Column(Modifier.fillMaxWidth().padding(20.dp)) {
                            Text("Your school workspace", color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
                            Spacer(Modifier.height(6.dp))
                            Text(
                                if (identity.isOffline) "You are offline. Only previously synchronised information is available; actions are disabled until your session is verified online." else "Only apps enabled for your account are shown. Your school remains the source of truth.",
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
                                        Icon(tile.icon, contentDescription = null, tint = schoolAccent)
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



@Composable
private fun ModuleDataScreen(moduleKey: String, title: String, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val store = remember { SessionStore(context) }
    var records by remember { mutableStateOf<List<CachedRecord>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var lastSynced by remember { mutableStateOf<Long?>(null) }

    LaunchedEffect(moduleKey) {
        loading = true
        records = withContext(Dispatchers.IO) {
            AcademiaLinkDatabase.get(context).mobileDao().cachedRecords(
                schoolId = store.schoolId(),
                userId = store.userId()
            )
        }
        lastSynced = records.maxOfOrNull { it.updatedAt }
        loading = false
    }

    val contentTypes = when (moduleKey) {
        "students", "portals" -> listOf("students")
        "results", "examinations" -> listOf("results")
        "fees", "basic-finance", "accounting" -> listOf("fee_invoices", "fee_payments", "expenses")
        "attendance" -> listOf("attendance_sessions", "attendance_records")
        "academics" -> listOf("class_sections", "subjects", "academic_years")
        "timetable" -> listOf("timetable_entries")
        "communication", "notifications" -> listOf("announcements")
        else -> emptyList()
    }
    val snapshots = records.filter { it.recordType in contentTypes }

    Column(modifier.padding(20.dp).verticalScroll(rememberScrollState())) {
        Text(title, color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Bold)
        Text("Saved school information for this signed-in account.", color = Muted, fontSize = 13.sp)
        Spacer(Modifier.height(12.dp))
        if (loading) {
            CircularProgressIndicator()
        } else {
            Text(
                lastSynced?.let { "Last synced: " + java.text.DateFormat.getDateTimeInstance().format(java.util.Date(it)) }
                    ?: "No offline snapshot yet. Connect to your school to synchronise.",
                color = Muted, fontSize = 11.sp
            )
            Spacer(Modifier.height(12.dp))
            if (snapshots.isEmpty()) {
                Text(
                    if (contentTypes.isEmpty()) "This module's mobile data view is not connected yet. Use the web ERP for its full workflow."
                    else "No records are available in the latest authorised offline snapshot.",
                    color = Muted
                )
            } else {
                snapshots.forEach { snapshot ->
                    val array = try { org.json.JSONArray(snapshot.payload) } catch (_: Exception) { org.json.JSONArray() }
                    if (array.length() > 0) {
                        Text(
                            snapshot.recordType.replace('_', ' ').replaceFirstChar { it.uppercase() },
                            color = MaterialTheme.colorScheme.secondary, fontWeight = FontWeight.SemiBold, fontSize = 15.sp
                        )
                        Spacer(Modifier.height(6.dp))
                    }
                    for (index in 0 until array.length()) {
                        val item = array.optJSONObject(index) ?: continue
                        val heading = when (snapshot.recordType) {
                            "students" -> {
                                val user = item.optJSONObject("user")
                                listOf(user?.optString("first_name"), user?.optString("last_name"))
                                    .filterNot { it.isNullOrBlank() }.joinToString(" ")
                                    .ifBlank { item.optString("admission_number", "Learner") }
                            }
                            "results" -> item.optString("subject", "Assessment result")
                            "fee_invoices" -> item.optString("invoice_number", "Fee invoice")
                            "fee_payments" -> item.optString("receipt_number", "Fee payment")
                            "announcements" -> item.optString("title", "School announcement")
                            "attendance_sessions" -> "Attendance • " + item.optString("date")
                            "attendance_records" -> "Attendance mark • " + item.optString("status").replaceFirstChar { it.uppercase() }
                            "class_sections" -> "Class " + item.optString("section_name")
                            "subjects" -> item.optString("name", "Subject")
                            "academic_years" -> item.optString("name", "Academic year")
                            "timetable_entries" -> "${item.optString("day")} • ${item.optString("period")} • ${item.optString("subject")} "
                            else -> snapshot.recordType.replace('_', ' ')
                        }
                        val detail = when (snapshot.recordType) {
                            "students" -> "Admission: ${item.optString("admission_number")} • Class ID: ${item.optString("current_class")}"
                            "results" -> "Status: ${item.optString("status")} • Grade: ${item.optString("grade")}"
                            "fee_invoices" -> "Amount: ${item.optString("currency")} ${item.optString("amount")} • Status: ${item.optString("status")}"
                            "fee_payments" -> "Amount: ${item.optString("currency")} ${item.optString("amount")} • Status: ${item.optString("status")}"
                            "announcements" -> item.optString("content")
                            "attendance_sessions" -> "Class ID: ${item.optString("class_section")}"
                            "attendance_records" -> "Session: ${item.optString("session")} • Learner ID: ${item.optString("student")}" + item.optString("notes").takeIf { it.isNotBlank() }?.let { " • $it" }.orEmpty()
                            "class_sections" -> "Section: ${item.optString("section_name")} • Campus ID: ${item.optString("campus")}"
                            "subjects" -> item.optString("code")
                            "timetable_entries" -> "${item.optString("start_time")}–${item.optString("end_time")} • ${item.optString("class_name")} • ${item.optString("classroom")}"
                            else -> ""
                        }
                        Card(
                            modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
                            shape = RoundedCornerShape(14.dp),
                            colors = CardDefaults.cardColors(containerColor = Color.White)
                        ) {
                            Column(Modifier.padding(14.dp)) {
                                Text(heading, color = Ink, fontWeight = FontWeight.SemiBold)
                                if (detail.isNotBlank()) {
                                    Spacer(Modifier.height(4.dp))
                                    Text(detail, color = Muted, fontSize = 12.sp)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}


private data class RosterStudent(
    val id: String,
    val name: String,
    val admissionNumber: String,
    val currentClassId: String
)
private data class AttendanceClass(
    val id: String,
    val name: String,
    val finalizedToday: Boolean,
    val sessionId: String?
)

@Composable
private fun AttendanceCaptureScreen(api: MobileApi, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var classes by remember { mutableStateOf<List<AttendanceClass>>(emptyList()) }
    var students by remember { mutableStateOf<List<RosterStudent>>(emptyList()) }
    var existingMarks by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var selectedClass by remember { mutableStateOf<AttendanceClass?>(null) }
    val statuses = remember { mutableStateMapOf<String, String>() }
    var loading by remember { mutableStateOf(true) }
    var submitting by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("Loading your assigned class registers...") }

    LaunchedEffect(Unit) {
        loading = true
        try {
            val cached = withContext(Dispatchers.IO) {
                val store = SessionStore(context)
                AcademiaLinkDatabase.get(context).mobileDao().cachedRecords(
                    schoolId = store.schoolId(), userId = store.userId()
                )
            }
            fun array(type: String): org.json.JSONArray {
                val raw = cached.firstOrNull { it.recordType == type }?.payload ?: "[]"
                return try { org.json.JSONArray(raw) } catch (_: Exception) { org.json.JSONArray() }
            }
            val levelNames = mutableMapOf<String, String>()
            val levels = array("class_levels")
            for (index in 0 until levels.length()) {
                val item = levels.optJSONObject(index) ?: continue
                levelNames[item.optString("id")] = item.optString("name")
            }
            val today = java.time.LocalDate.now().toString()
            val sessionByClass = mutableMapOf<String, Pair<String, Boolean>>()
            val sessions = array("attendance_sessions")
            for (index in 0 until sessions.length()) {
                val item = sessions.optJSONObject(index) ?: continue
                if (item.optString("date") == today) {
                    sessionByClass[item.optString("class_section")] =
                        item.optString("id") to item.optBoolean("is_finalized")
                }
            }
            val sessionIds = sessionByClass.values.map { it.first }.toSet()
            val marks = mutableMapOf<String, String>()
            val markArray = array("attendance_records")
            for (index in 0 until markArray.length()) {
                val item = markArray.optJSONObject(index) ?: continue
                if (item.optString("session") in sessionIds) {
                    marks[item.optString("student")] = item.optString("status", "present")
                }
            }
            existingMarks = marks

            val classArray = array("class_sections")
            classes = buildList {
                for (index in 0 until classArray.length()) {
                    val item = classArray.optJSONObject(index) ?: continue
                    val id = item.optString("id")
                    val section = item.optString("section_name")
                    val level = levelNames[item.optString("class_level")].orEmpty()
                    val todaySession = sessionByClass[id]
                    add(AttendanceClass(
                        id = id,
                        name = listOf(level, section).filter { it.isNotBlank() }.joinToString(" "),
                        finalizedToday = todaySession?.second == true,
                        sessionId = todaySession?.first
                    ))
                }
            }
            val studentArray = array("students")
            students = buildList {
                for (index in 0 until studentArray.length()) {
                    val item = studentArray.optJSONObject(index) ?: continue
                    val user = item.optJSONObject("user")
                    val name = listOf(user?.optString("first_name"), user?.optString("last_name"))
                        .filterNot { it.isNullOrBlank() }.joinToString(" ")
                        .ifBlank { item.optString("admission_number", "Learner") }
                    add(RosterStudent(
                        id = item.optString("id"),
                        name = name,
                        admissionNumber = item.optString("admission_number"),
                        currentClassId = item.optString("current_class")
                    ))
                }
            }
            message = if (classes.isEmpty()) "No assigned classes are available in the latest offline snapshot." else "Choose a class to take today's register."
        } catch (error: Exception) {
            message = error.message ?: "Unable to load attendance data."
        } finally {
            loading = false
        }
    }

    Column(modifier.padding(20.dp).verticalScroll(rememberScrollState())) {
        Text("Attendance", color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Bold)
        Text("Teacher register • Today's date", color = Muted)
        Spacer(Modifier.height(12.dp))
        if (loading) {
            CircularProgressIndicator()
        } else if (selectedClass == null) {
            if (classes.isEmpty()) Text(message, color = Muted)
            classes.forEach { item ->
                Card(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp).clickable {
                        selectedClass = item
                        statuses.clear()
                        students.filter { it.currentClassId == item.id }.forEach { student ->
                            statuses[student.id] = existingMarks[student.id] ?: "present"
                        }
                    },
                    shape = RoundedCornerShape(16.dp),
                    colors = CardDefaults.cardColors(containerColor = Color.White)
                ) {
                    Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(item.name, color = Ink, fontWeight = FontWeight.SemiBold)
                            Text(if (item.finalizedToday) "Register already submitted" else "Ready to take attendance", color = Muted, fontSize = 12.sp)
                        }
                        Icon(Icons.Default.ChevronRight, contentDescription = "Open register", tint = MaterialTheme.colorScheme.primary)
                    }
                }
            }
        } else {
            val activeClass = selectedClass!!
            val classStudents = students.filter { it.currentClassId == activeClass.id }
            Text(activeClass.name, color = Ink, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            TextButton(onClick = { selectedClass = null; statuses.clear() }) { Text("Back to classes") }
            if (activeClass.finalizedToday) {
                Text("Today's register is already finalised. Corrections must be made through the authorised web workflow.", color = MaterialTheme.colorScheme.error)
            }
            if (classStudents.isEmpty()) {
                Text("No learners are available for this class in the latest sync.", color = Muted)
            }
            classStudents.forEach { student ->
                AttendanceStudentRow(
                    student = student,
                    status = statuses[student.id] ?: "present",
                    onStatusChange = { statuses[student.id] = it }
                )
            }
            Spacer(Modifier.height(12.dp))
            Button(
                onClick = {
                    scope.launch {
                        submitting = true
                        try {
                            val response = withContext(Dispatchers.IO) {
                                api.submitAttendance(
                                    activeClass.id,
                                    java.time.LocalDate.now().toString(),
                                    classStudents.map { AttendanceSubmission(it.id, statuses[it.id] ?: "present") }
                                )
                            }
                            message = response.optString("message", "Attendance submitted.")
                            MobileSyncScheduler.schedule(context)
                            selectedClass = null
                            statuses.clear()
                        } catch (error: Exception) {
                            message = error.message ?: "Unable to submit attendance. Check your connection."
                        } finally {
                            submitting = false
                        }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
                enabled = !submitting && !activeClass.finalizedToday && classStudents.isNotEmpty()
            ) {
                if (submitting) CircularProgressIndicator(Modifier.size(18.dp), color = Color.White, strokeWidth = 2.dp)
                else Text("Submit attendance")
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(message, color = Muted, fontSize = 12.sp)
    }
}

@Composable
private fun AttendanceStudentRow(
    student: RosterStudent,
    status: String,
    onStatusChange: (String) -> Unit
) {
    var expanded by remember { mutableStateOf(false) }
    Card(
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = Color.White)
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(Modifier.weight(1f)) {
                Text(student.name, color = Ink, fontWeight = FontWeight.SemiBold)
                Text(student.admissionNumber, color = Muted, fontSize = 11.sp)
            }
            Box {
                TextButton(onClick = { expanded = true }) { Text(status.replaceFirstChar { it.uppercase() }) }
                DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                    listOf("present", "absent", "late", "excused").forEach { option ->
                        DropdownMenuItem(
                            text = { Text(option.replaceFirstChar { it.uppercase() }) },
                            onClick = { onStatusChange(option); expanded = false }
                        )
                    }
                }
            }
        }
    }
}
