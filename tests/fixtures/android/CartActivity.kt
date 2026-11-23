package com.petland.carrito

import android.os.Bundle
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import com.petland.R
import com.petland.databinding.ActivityCarritoBinding

class CarritoActivity : AppCompatActivity() {

    private lateinit var binding: ActivityCarritoBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCarritoBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.tvNombreMascota.text = getString(R.string.titulo_carrito)
        mostrarAviso(3)
    }

    private fun mostrarAviso(unidades: Int) {
        // Solo se avisa con pocas unidades
        binding.tvAvisoStock.visibility = if (unidades < 5) View.VISIBLE else View.GONE
    }

    fun alPulsarPagar(vista: View) {
        binding.tarjetaMascota.isEnabled = false
    }
}
