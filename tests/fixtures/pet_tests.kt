class PetRepositoryTest {
    private val api: PetApi = mock()

    @Test
    fun `returns empty when there are no pets`() {
        whenever(api.fetchAll("x")).thenReturn(emptyList())
        val repo = PetRepository(api)
        assertTrue(repo.searchPets("x").isEmpty())
    }
}
