package com.petland.cart;

import android.os.Bundle;
import android.widget.TextView;
import androidx.appcompat.app.AppCompatActivity;
import com.petland.R;

public class CartActivityJava extends AppCompatActivity {

    private static final int MAX_PRODUCTS = 20;
    private TextView tvPetName;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_cart);
        tvPetName = findViewById(R.id.tv_pet_name);
        tvPetName.setText(getString(R.string.cart_title));
        showNotice(3, 'x');
    }

    private void showNotice(int quantity, char mark) {
        String text = "Products: " + quantity;
        if (quantity > MAX_PRODUCTS) {
            text = """
                Too many products
                """;
        }
        tvPetName.setText(text);
    }
}
