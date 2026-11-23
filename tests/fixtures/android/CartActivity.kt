package com.petland.cart

import android.os.Bundle
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import com.petland.R
import com.petland.databinding.ActivityCartBinding

class CartActivity : AppCompatActivity() {

    private lateinit var binding: ActivityCartBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCartBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.tvPetName.text = getString(R.string.cart_title)
        showStockNotice(3)
    }

    private fun showStockNotice(units: Int) {
        // Only warn when few units are left
        binding.tvStockNotice.visibility = if (units < 5) View.VISIBLE else View.GONE
    }

    fun onPayClicked(rootView: View) {
        binding.petCard.isEnabled = false
    }
}
