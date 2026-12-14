package com.acme.orders;

import java.util.List;
import java.util.Optional;

/**
 * Servicio de pedidos: calcula totales y valida el estado.  // allow-spanish
 */
@Service
public class OrderService {

    private final OrderRepository repository;

    public OrderService(OrderRepository repository) {
        this.repository = repository;
    }

    @Transactional(readOnly = true)
    public Optional<Order> find(long id) {
        return repository.findById(id);
    }

    public void cancel(Order order) {
        if (order.isShipped()) {
            throw new IllegalStateException("No se puede cancelar un pedido que ya salió del almacén");  // allow-spanish
        }
        order.setStatus(Status.CANCELLED);
    }
}
