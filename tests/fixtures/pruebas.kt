class MascotaRepositoryTest {
    private val api: MascotaApi = mock()

    @Test
    fun `devuelve vacio cuando no hay mascotas`() {
        whenever(api.listar("x")).thenReturn(emptyList())
        val repo = MascotaRepository(api)
        assertTrue(repo.buscarMascotas("x").isEmpty())
    }
}
