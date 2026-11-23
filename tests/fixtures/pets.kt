package com.shop.pets

import javax.inject.Inject

data class Pet(val petName: String, val age: Int)

class PetRepository @Inject constructor(private val api: PetApi) {
    /** Searches pets by name */
    fun searchPets(petName: String): List<Pet> {
        val url = "https://api.shop.com/pets?name=$petName"
        println("hello searching ${petName.trim()} in $url")
        return api.fetchAll(petName)
    }

    companion object {
        const val MAX_RESULTS = 50
    }
}
