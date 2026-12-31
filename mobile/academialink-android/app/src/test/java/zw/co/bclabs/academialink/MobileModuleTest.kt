package zw.co.bclabs.academialink

import org.junit.Assert.assertEquals
import org.junit.Test

class MobileModuleTest {
    @Test
    fun applicationPackageUsesAcademiaLinkIdentity() {
        assertEquals("zw.co.bclabs.academialink", BuildConfig.APPLICATION_ID)
    }
}
