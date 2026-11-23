package com.petland.carrito;

import android.os.Bundle;
import android.widget.TextView;
import androidx.appcompat.app.AppCompatActivity;
import com.petland.R;

public class CarritoJava extends AppCompatActivity {

    private static final int MAX_PRODUCTOS = 20;
    private TextView tvNombreMascota;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_carrito);
        tvNombreMascota = findViewById(R.id.tv_nombre_mascota);
        tvNombreMascota.setText(getString(R.string.titulo_carrito));
        mostrarAviso(3, 'x');
    }

    private void mostrarAviso(int cantidad, char marca) {
        String texto = "Productos: " + cantidad;
        if (cantidad > MAX_PRODUCTOS) {
            texto = """
                Demasiados productos
                """;
        }
        tvNombreMascota.setText(texto);
    }
}
