package com.petland.detail

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView
import androidx.fragment.app.Fragment
import com.petland.R

class DetailFragment : Fragment() {

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? = inflater.inflate(R.layout.fragment_detail, container, false)

    override fun onViewCreated(rootView: View, savedInstanceState: Bundle?) {
        super.onViewCreated(rootView, savedInstanceState)
        val petName = rootView.findViewById<TextView>(R.id.tv_pet_name)
        val payButton: Button = rootView.findViewById(R.id.btn_pay)
        petName.setText(R.string.cart_title)
        payButton.setOnClickListener { petName.visibility = View.GONE }
        if (rootView.id == android.R.id.content) {
            payButton.setBackgroundResource(R.drawable.button_background)
        }
    }
}
