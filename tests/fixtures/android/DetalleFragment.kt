package com.petland.detalle

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView
import androidx.fragment.app.Fragment
import com.petland.R

class DetalleFragment : Fragment() {

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? = inflater.inflate(R.layout.fragment_detalle, container, false)

    override fun onViewCreated(vista: View, savedInstanceState: Bundle?) {
        super.onViewCreated(vista, savedInstanceState)
        val nombre = vista.findViewById<TextView>(R.id.tv_nombre_mascota)
        val pagar: Button = vista.findViewById(R.id.btn_pagar)
        nombre.setText(R.string.titulo_carrito)
        pagar.setOnClickListener { nombre.visibility = View.GONE }
        if (vista.id == android.R.id.content) {
            pagar.setBackgroundResource(R.drawable.fondo_boton)
        }
    }
}
