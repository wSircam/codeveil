package com.tienda.mascotas

import javax.inject.Inject

data class Mascota(val nombre: String, val edad: Int)

class MascotaRepository @Inject constructor(private val api: MascotaApi) {
    /** Busca mascotas por nombre */
    fun buscarMascotas(nombre: String): List<Mascota> {
        val url = "https://api.tienda.com/mascotas?nombre=$nombre"
        println("hola buscando ${nombre.trim()} en $url")
        return api.listar(nombre)
    }

    companion object {
        const val MAX_RESULTADOS = 50
    }
}
